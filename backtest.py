from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd
from fractal.core.entities.simple.perp import SimplePerpEntity, SimplePerpGlobalState

ROOT = Path(__file__).resolve().parent
INITIAL = 1_000_000.0
TARGET, LOWER, UPPER = 0.183, 0.053, 0.734
FEE, SLIP, GAS = 0.001, 0.001, 2.0
START = pd.Timestamp("2025-01-01", tz="UTC")
END = pd.Timestamp("2026-01-01", tz="UTC")


def load_market():
    path = ROOT / "data/hourly.csv"
    manifest = json.loads((ROOT / "data/sources.json").read_text())
    if sha256(path.read_bytes()).hexdigest() != manifest["hourly_sha256"]:
        raise ValueError("Market snapshot checksum mismatch")
    data = pd.read_csv(path, index_col="time", parse_dates=True)
    daily = data.funding.rolling(24).sum()
    data["daily_carry"] = pd.concat([daily, data.funding.rolling(168).sum() / 7], axis=1).min(axis=1)
    data["prior_high"] = data.high.shift(1)
    return data.loc[START:END]


class Portfolio:
    def __init__(self, scale):
        self.perp = SimplePerpEntity(trading_fee=0, max_leverage=50)
        self.perp.action_deposit(INITIAL)
        self.qty = 0.0
        self.scale = scale
        self.funding = self.fees = self.slippage = self.gas = self.turnover = 0.0

    def nav(self, spot):
        return self.qty * spot + self.perp.balance

    def trade(self, row, target, time, reason, trades):
        nav = self.nav(row.spot)
        old = self.qty
        if target == 1:
            new = 0.0
        else:
            fraction = 1 - target
            direction = np.sign(fraction * nav - old * row.spot)
            cost_rate = (FEE + SLIP) * self.scale
            numerator = fraction * (nav - GAS + direction * old * row.spot * cost_rate)
            new = numerator / (row.spot * (1 + fraction * direction * cost_rate))
        change = new - old
        notional = abs(change) * row.spot
        fees, slippage = notional * FEE * self.scale, notional * SLIP * self.scale
        transfer = -change * row.spot - fees - slippage - GAS
        if change < 0 and self.perp.size:
            self.perp.action_open_position(min(-change, -self.perp.size))
        if transfer >= 0:
            self.perp.action_deposit(transfer)
        else:
            self.perp.action_withdraw(-transfer)
        if change > 0:
            self.perp.action_open_position(-change)
        self.qty = new
        self.fees += fees
        self.slippage += slippage
        self.gas += GAS
        self.turnover += notional
        assert abs(self.perp.size + new) < 1e-8
        assert abs(self.nav(row.spot) - (nav - fees - slippage - GAS)) < 1e-6
        trades.append(dict(time=time, reason=reason, units=change, spot=row.spot, mark=row.mark,
                           fees=fees, slippage=slippage, gas=GAS, nav=self.nav(row.spot)))

    def advance(self, row, first):
        prev = self.perp.size
        if prev and not first and row.prior_high >= self.perp.liquidation_price:
            self.perp.update_state(SimplePerpGlobalState(mark_price=row.prior_high))
        self.funding -= self.perp.size * row.mark * row.funding
        self.perp.update_state(SimplePerpGlobalState(mark_price=row.mark, funding_rate=row.funding))
        return prev != 0 and self.perp.size == 0


def simulate(data, strategy, scale=1, horizon=14):
    book = Portfolio(scale)
    orders, rows = [], []
    signal = None
    stopped = False
    for row in data.itertuples():
        time = row.Index
        first = time == data.index[0]
        liquidated = book.advance(row, first)
        if liquidated:
            book.trade(row, 1, time, "liquidation", orders)
            stopped = True
        elif first:
            book.trade(row, TARGET, time, "entry", orders)
        elif time == data.index[-1] and not stopped:
            book.trade(row, 1, time, "exit", orders)
        elif signal and not stopped:
            book.trade(row, TARGET, time, signal, orders)
        signal = None
        nav = book.nav(row.spot)
        alpha = book.perp.balance / nav
        if not stopped and strategy != "static" and time != data.index[-1]:
            if alpha < LOWER:
                signal = "protect"
            elif strategy == "band" and alpha > UPPER:
                signal = "expand"
            elif strategy == "adaptive" and alpha > TARGET:
                extra = (alpha - TARGET) * nav
                round_trip = 2 * (GAS + (FEE + SLIP) * scale * extra)
                if extra >= 10_000 and horizon * row.daily_carry * extra > round_trip:
                    signal = "expand"
        rows.append((time, nav, alpha, book.funding, book.fees, book.slippage, book.gas,
                     book.turnover, int(stopped)))
    frame = pd.DataFrame(rows, columns=["time", "nav", "alpha", "funding", "fees", "slippage",
                                        "gas", "turnover", "liquidated"]).set_index("time")
    return frame, pd.DataFrame(orders)


def lending(data):
    growth = (1 + data.aave_apy_pct.shift(1) / 100) ** (1 / 8760)
    nav = (INITIAL - GAS) * growth.fillna(1).cumprod()
    nav.iloc[-1] -= GAS
    frame = pd.DataFrame(0.0, index=data.index, columns=["funding", "fees", "slippage", "turnover", "liquidated"])
    frame["gas"] = GAS
    frame.iloc[-1, frame.columns.get_loc("gas")] += GAS
    frame["nav"] = nav
    return frame


def metrics(frame, orders):
    nav = frame.nav
    days = (nav.index[-1] - nav.index[0]).total_seconds() / 86400
    high = nav.cummax().clip(lower=INITIAL)
    last = frame.iloc[-1]
    return dict(pnl=nav.iloc[-1] - INITIAL, apy=100*((nav.iloc[-1]/INITIAL)**(365/days)-1),
                max_dd=100*(nav/high-1).min(), funding=last.funding, fees=last.fees,
                slippage=last.slippage, gas=last.gas, turnover_pct=100*last.turnover/INITIAL,
                resets=int(orders.reason.isin(["protect", "expand"]).sum()) if len(orders) else 0,
                liquidations=int(last.liquidated))


def run():
    data = load_market()
    folder = ROOT / "results"
    folder.mkdir(exist_ok=True)
    curves, summaries, transactions, regimes = {}, {}, [], []
    for name in ["band", "adaptive", "static", "aave"]:
        path, orders = (lending(data), pd.DataFrame()) if name == "aave" else simulate(data, name)
        curves[name] = path.nav
        summaries[name] = metrics(path, orders)
        if len(orders):
            transactions.append(orders.assign(strategy=name))
        middle = pd.Timestamp("2025-07-01", tz="UTC")
        for period, start, end in [("H1", START, middle), ("H2", middle, END)]:
            initial = INITIAL if start == START else path.at[start, "nav"]
            regimes.append(dict(strategy=name, period=period, net_return_pct=100*(path.at[end,"nav"]/initial-1),
                                eth_return_pct=100*(data.at[end,"spot"]/data.at[start,"spot"]-1)))
    stress = []
    for scale, horizon in [(0.5, 14), (2, 14), (1, 7), (1, 28)]:
        path, orders = simulate(data, "adaptive", scale, horizon)
        stress.append(dict(cost_multiplier=scale, horizon_days=horizon, **metrics(path, orders)))
    for name, result in {"nav":pd.DataFrame(curves), "summary":pd.DataFrame(summaries).T,
                         "trades":pd.concat(transactions, ignore_index=True), "regimes":pd.DataFrame(regimes),
                         "sensitivity":pd.DataFrame(stress)}.items():
        result.to_csv(folder / f"{name}.csv", index=name in {"summary","nav"}, lineterminator="\n")


if __name__ == "__main__":
    run()

