from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from time import sleep
from urllib.request import urlopen
from zipfile import ZipFile

import pandas as pd

ROOT = Path(__file__).resolve().parent
BASE = "https://data.binance.vision/data/"
AAVE = "https://yields.llama.fi/chart/aa70268e-4b52-42bf-a116-608b370f9501"
SOURCES = {
    "spot": "spot/monthly/klines/ETHUSDT/1h/ETHUSDT-1h-",
    "mark": "futures/um/monthly/markPriceKlines/ETHUSDT/1h/ETHUSDT-1h-",
    "funding": "futures/um/monthly/fundingRate/ETHUSDT/ETHUSDT-fundingRate-",
}
START = pd.Timestamp("2024-12-01", tz="UTC")
END = pd.Timestamp("2026-01-01", tz="UTC")


def fetch(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=40) as response:
                return response.read()
        except OSError:
            if attempt == 2:
                raise
            sleep(2 ** attempt)


def read_month(task):
    kind, month = task
    url = BASE + SOURCES[kind] + month + ".zip"
    body = fetch(url)
    digest = sha256(body).hexdigest()
    if fetch(url + ".CHECKSUM").decode().split()[0] != digest:
        raise ValueError(url)
    with ZipFile(BytesIO(body)) as archive:
        with archive.open(archive.namelist()[0]) as stream:
            raw = pd.read_csv(stream, header=None, dtype=str)
    raw = raw.loc[raw[0].str.isdigit()].astype(float)
    stamp = raw[0].astype("int64")
    time = pd.to_datetime(stamp, unit="us" if stamp.iloc[0] > 10**14 else "ms", utc=True)
    if kind == "funding":
        if not raw[1].eq(8).all() or (time - time.dt.floor("8h")).max() > pd.Timedelta(seconds=10):
            raise ValueError("Unexpected funding schedule")
        frame = pd.DataFrame({"funding": raw[2].values}, index=time.dt.floor("8h"))
    else:
        frame = pd.DataFrame({kind: raw[1].values}, index=time)
        if kind == "mark":
            frame["high"] = raw[2].values
    return kind, frame, dict(url=url, sha256=digest)


def prepare():
    data = ROOT / "data"
    data.mkdir(exist_ok=True)
    months = pd.date_range(START, END, freq="MS").strftime("%Y-%m")
    with ThreadPoolExecutor(max_workers=6) as pool:
        parts = list(pool.map(read_month, [(k, m) for k in SOURCES for m in months]))
    streams = {}
    for kind in SOURCES:
        series = pd.concat([frame for key, frame, _ in parts if key == kind]).sort_index().loc[START:END]
        expected = pd.date_range(START, END, freq="8h" if kind == "funding" else "h")
        if not series.index.equals(expected) or series.isna().any().any():
            raise ValueError(f"Gaps or duplicates in {kind}")
        streams[kind] = series
    market = streams["spot"].join(streams["mark"]).join(streams["funding"]).fillna({"funding": 0})
    rates = pd.DataFrame(json.loads(fetch(AAVE))["data"])
    rates["time"] = pd.to_datetime(rates.timestamp, utc=True, format="mixed")
    rates = rates.set_index("time").sort_index().apyBase.dropna()
    if not rates.index.is_unique:
        raise ValueError("Duplicate Aave timestamp")
    observed = rates.reindex(market.index, method="ffill", tolerance=pd.Timedelta("3d"))
    if observed.isna().any():
        raise ValueError("Missing or stale Aave rate")
    market["aave_apy_pct"] = observed
    market.to_csv(data / "hourly.csv", index_label="time", lineterminator="\n")
    manifest = {"archives": [item for _, _, item in parts], "aave": AAVE,
                "hourly_sha256": sha256((data / "hourly.csv").read_bytes()).hexdigest()}
    (data / "sources.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    prepare()

