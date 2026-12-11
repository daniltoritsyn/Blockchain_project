from pathlib import Path
import math

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
s = pd.read_csv(RESULTS / "summary.csv", index_col=0)
nav = pd.read_csv(RESULTS / "nav.csv", index_col=0, parse_dates=True)
reg = pd.read_csv(RESULTS / "regimes.csv")
stress = pd.read_csv(RESULTS / "sensitivity.csv")
names = {"band":"Постоянные границы", "adaptive":"Фильтр funding", "static":"Статическая позиция", "aave":"Aave V3 USDC"}
palette = ["#14655B", "#A44C1D", "#626B82", "#27659C"]
ink, muted = "#172A36", "#4E626B"
for normal, bold in [(Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
                     (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
                     (Path("/System/Library/Fonts/Supplemental/Arial.ttf"), Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"))]:
    if normal.exists() and bold.exists():
        break
else:
    raise FileNotFoundError("Install Arial or DejaVu Sans")
for face, file in [("Body",normal),("Bold",bold)]:
    pdfmetrics.registerFont(TTFont(face, str(file)))

c = Canvas(str(ROOT / "report.pdf"), pagesize=A4, invariant=1)
c.setTitle("ETH spot–perpetual. Окупается ли увеличение позиции?")
W, H = A4
L, R = 44, W-44
y = H

def fmt(value, digits=2):
    return f"{value:,.{digits}f}".replace(","," ").replace(".",",")

def label(x, top, value, size=10, face="Body", color=ink):
    c.setFillColor(colors.HexColor(color))
    c.setFont(face, size)
    c.drawString(x, top, value)

def page(num, title):
    global y
    label(L,H-38,"ETH  /  SPOT–PERPETUAL",9,"Bold",palette[0])
    c.setStrokeColor(colors.HexColor("#CFDAD8"))
    c.line(L,H-49,R,H-49)
    label(L,H-85,title,22,"Bold")
    label(L,25,"Историческое исследование  ·  ETH/USDT  ·  2025",8,"Body",muted)
    label(R-27,25,f"{num} / 5",8,"Body",muted)
    y = H-108

def para(value, size=11):
    global y
    style = ParagraphStyle("text",fontName="Body",fontSize=size,leading=size*1.45,textColor=colors.HexColor(ink))
    p = Paragraph(value,style)
    _, height = p.wrap(R-L,700)
    y -= height
    p.drawOn(c,L,y)
    y -= 10
    assert y > 32, value

def sub(value):
    global y
    y -= 9
    label(L,y,value,13,"Bold",palette[0])
    y -= 14

def table(headers, rows, offsets):
    global y
    for i, row in enumerate([headers,*rows]):
        if i == 0:
            c.setFillColor(colors.HexColor("#E5F0ED"))
            c.rect(L,y-16,R-L,22,fill=1,stroke=0)
        for v,dx in zip(row,offsets):
            label(L+dx+4,y-9,str(v),9.2,"Bold" if i==0 else "Body")
        y -= 24
    y -= 5

def plot(frame, ticks, height, legend):
    global y
    x0,x1 = L+37,R-6
    top,bottom = y-12,y-height+25
    def xy(i,v):
        return (x0+(x1-x0)*i/(len(frame)-1),bottom+(top-bottom)*(v-ticks[0])/(ticks[-1]-ticks[0]))
    for val in ticks:
        yy=xy(0,val)[1]
        label(L,yy-3,fmt(val,0),8,"Body",muted)
        c.setStrokeColor(colors.HexColor("#D7E0E2"))
        c.line(x0,yy,x1,yy)
    for k,key in enumerate(frame):
        line=c.beginPath()
        for i,v in enumerate(frame[key]):
            (line.moveTo if i==0 else line.lineTo)(*xy(i,v))
        c.setStrokeColor(colors.HexColor(palette[k]))
        c.setLineWidth(1.25)
        c.drawPath(line)
    for i in [0,len(frame)//4,len(frame)//2,3*len(frame)//4,len(frame)-1]:
        xx=xy(i,0)[0]
        label(xx-13,bottom-13,frame.index[i].strftime("%d.%m"),7.8,"Body",muted)
    y-=height+8
    for k,name in enumerate(legend):
        label(L+k*126,y,name,8,"Bold",palette[k])
    y-=20

a, b = s.loc["adaptive"], s.loc["band"]
difference = a.pnl-b.pnl
page(1,"Когда стоит увеличить позицию в ETH?")
para("Исследуем портфель из двух позиций. Покупаем ETH на споте и открываем шорт на такое же количество ETH по бессрочному фьючерсу. При положительной ставке funding шорт получает выплаты. Если ETH дорожает, убыток по шорту уменьшает доступный залог. Мы проверяем, стоит ли увеличивать позицию, когда залога больше целевого уровня, а недавние ставки funding позволяют рассчитывать на покрытие расходов по сделке.")
sub("Результат за календарный 2025 год")
para(f"При начальном капитале 1 млн долл. фильтр заработал {fmt(a.pnl,0)} долл. после издержек. Контроллер с постоянными границами заработал {fmt(b.pnl,0)} долл. Фильтр получил дополнительно {fmt(a.funding-b.funding,0)} долл. funding. Этого оказалось недостаточно, чтобы оплатить дополнительные операции.")
sub("Доходность с начала года, % капитала")
chart = (nav.resample("D").last()/1_000_000-1)*100
plot(chart, list(range(math.floor(chart.min().min()), math.ceil(chart.max().max())+1)), 155, names.values())
para("Рис. 1. Последняя оценка капитала за каждый день UTC. Стартовый капитал общий для четырёх вариантов. Статическая позиция после ликвидации закрыла спот и до конца года держала деньги.",9.5)
sub("Что сравнивается")
para("Два правила управления залогом по-разному решают, когда увеличивать позицию. Для сравнения также рассматриваем хедж с фиксированным начальным плечом и вклад USDC в Aave V3. Прибыль измеряем после закрытия позиций.")
sub("Вклад фильтра по отношению к постоянным границам, долл.")
gap = (nav.adaptive - nav.band).resample("D").last().to_frame("gap")
plot(gap, [-400, -200, 0, 200, 400, 600], 105, [])
para("Рис. 2. Разность стоимости двух портфелей. Положительные значения показывают преимущество фильтра. К концу года разность стала отрицательной.",9.5)
c.showPage()

page(2,"Портфель и правила решения")
sub("Две позиции и отдельный залог")
para("Пусть S — спотовая цена ETH, F — цена маркировки фьючерса, q — количество ETH на споте. На фьючерсе держим −q ETH. Обозначим через M средства на фьючерсном счёте с учётом переоценки. Тогда стоимость портфеля V = qS + M, а доля залога α = M/V. При неизменном q изменение V за час до издержек равно q(ΔS − ΔF) + qFr, где r — ставка в момент расчёта. Положительный r приносит деньги шорту.")
sub("Правило из статьи")
para("Границы для ETH взяты из таблиц VII, XXII и XXIII статьи [1]. Целевая доля залога α* = 0,183 соответствует начальному плечу шорта около 4,46. На каждом часовом открытии рассчитываем α. Если она падает ниже 0,053 или поднимается выше 0,734, на следующем открытии возвращаем её к цели. Нижняя граница позволяет сократить шорт, когда залог близок к порогу ликвидации.")
sub("Наше изменение")
para("Обе стратегии используют одну нижнюю границу. Когда α выше цели, оцениваем дополнительный номинал B = (α − α*)V. Сравниваем сумму ставок за последние 24 часа со средней суточной суммой за семь дней. Меньшее значение берём как прогноз суточной ставки f. Так оценка учитывает и короткие всплески, и недавнее снижение ставок.")
para("Сигнал на увеличение возникает при B ≥ 10 000 долл. и 14 × f × B > 2 × (0,002B + 2). Левая часть неравенства оценивает выплаты за 14 дней при сохранении прогнозной ставки. Правая учитывает расходы на увеличение позиции и обратную сделку. Сокращение шорта при нехватке залога от прогноза не зависит.")
sub("Параметры и целевая величина")
para("Сравниваем прибыль после издержек при одинаковом правиле защиты залога. Обе позиции имеют одинаковый размер в ETH. Для сохранения шорта маржа должна оставаться выше порога поддержки. Границы, горизонт 14 дней и ориентир минимальной сделки взяты из [1]. Окна в 1 и 7 дней и резерв на обратную сделку заданы в проекте. По результатам 2025 года параметры основной версии не подбирались.")
c.showPage()

page(3,"Данные и порядок исполнения")
sub("Один календарь для четырёх портфелей")
para("Из открытых архивов Binance [3] загружаем часовые свечи ETH/USDT на споте и часовые свечи цены маркировки фьючерса USD-M, а также фактические восьмичасовые ставки funding. Данные декабря 2024 года дают начальную историю ставок. Торгуем с 1 января 2025 года до 1 января 2026 года, обе отметки в 00:00 UTC. В расчёте 8 760 часовых интервалов и 8 761 оценка капитала. Авторы [1] калибровали границы на данных 2023–2024 годов.")
para("Загрузчик сверяет SHA-256 архивов с контрольными суммами Binance, переводит исходные метки времени в UTC и проверяет, что в часовой сетке нет пропусков или дубликатов, а выплаты идут по расписанию. Технический сдвиг метки funding до 10 секунд округляем к границе расчётного периода. Между выплатами начисление равно нулю. При пропуске ожидаемой ставки загрузчик останавливается.")
sub("Как проходит один час")
para("Если максимум цены маркировки за завершившийся час достиг цены ликвидации, шорт ликвидируется. Иначе на новом часовом открытии Fractal переоценивает шорт, начисляет funding держателю ранее открытой позиции и проверяет залог ещё раз. Затем исполняем сигнал, поданный час назад, и проверяем условия для следующего сигнала. В момент первого входа выплата за предыдущий период портфелю не начисляется.")
para("Сделки по споту и фьючерсу моделируем как одновременные. С изменённого спотового номинала списываем 10 базисных пунктов комиссии и 10 пунктов проскальзывания за обе позиции. Суммарная ставка взята из [1], её разбиение и газ в 2 долл. за операцию заданы в модели. При ребалансировке размер позиции рассчитываем так, чтобы залог достиг цели после оплаты расходов. Вход и выход тоже учитываем.")
sub("Ликвидация и альтернативный доход")
para("В fractal-defi [2] используем SimplePerpEntity с порогом поддержки 2% номинала. При ликвидации модель списывает остаток на счёте шорта. Спот продаём на ближайшем часовом открытии и прекращаем торговлю. Для вклада Aave V3 Ethereum USDC берём последнюю доступную базовую APY [4] без дополнительных наград. За час капитал умножаем на (1 + APY/100)^(1/8760) по ставке на начало интервала. Используем ставки возрастом до 72 часов и списываем по 2 долл. за вход и выход.")
c.showPage()

page(4,"Доход, расходы и риск")
table(["Стратегия","PnL, долл.","Год, %","Просадка, %","Сбросы","Ликв."],
      [[names[k],fmt(r.pnl,0),fmt(r.apy),fmt(r.max_dd,3),int(r.resets),int(r.liquidations)] for k,r in s.iterrows()],
      [0,147,231,303,397,458])
para("Доходность рассчитана за 365 суток. Просадка — худшее часовое отклонение от предыдущего пика капитала, включая начальный капитал. Сброс — исполненный возврат к цели, без входа, выхода и принудительного закрытия.",9.5)
sub("Из чего сложилась разница")
table(["Стратегия","Funding, $","Комиссии, $","Скольжение, $","Газ, $","Оборот¹, %"],
      [[names[k],fmt(r.funding,0),fmt(r.fees,0),fmt(r.slippage,0),fmt(r.gas,0),fmt(r.turnover_pct,1)] for k,r in s.iloc[:3].iterrows()],
      [0,133,211,297,395,441])
para("¹ Сумма абсолютных изменений спотового номинала, включая вход и выход, в процентах начального капитала. Фьючерсная нога имеет такое же количество ETH.",9)
extra_cost = (a.fees+a.slippage+a.gas)-(b.fees+b.slippage+b.gas)
para(f"Фильтр увеличивал позицию трижды и сокращал трижды. Контроллер с постоянными границами дважды сокращал позицию. Фильтр добавил {fmt(a.funding-b.funding,2)} долл. funding и {fmt(extra_cost,2)} долл. расходов. Ещё {fmt(abs(difference-(a.funding-b.funding)+extra_cost),2)} долл. разницы пришлось на переоценку базиса. В итоге фильтр уступил {fmt(abs(difference),2)} долл., при этом его максимальная просадка была на {fmt(a.max_dd-b.max_dd,3)} п.п. меньше.")
sub("Два рыночных периода")
halves = reg.pivot(index="strategy",columns="period",values="net_return_pct")
table(["Период","ETH, %","Границы, %","Фильтр, %","Статика, %","Aave, %"],
      [[p,fmt(reg.loc[reg.period.eq(p),"eth_return_pct"].iloc[0]),*[fmt(halves.at[k,p]) for k in names]] for p in ["H1","H2"]],
      [0,82,169,264,346,441])
para("За первое полугодие цена ETH снизилась на 25,54%, и портфель с фильтром немного опередил базовый. Во втором полугодии ETH вырос на 19,56%, и преимущество исчезло. 9 августа статический шорт достиг порога ликвидации. Две стратегии с управлением залогом продолжили торговать.")
c.showPage()

page(5,"Устойчивость и границы результата")
sub("Чувствительность правила")
table(["Издержки¹","Горизонт, дни","Доход, %","Просадка, %","Сбросы","Ликв."],
      [[fmt(r.cost_multiplier,1)+"×",int(r.horizon_days),fmt(r.apy),fmt(r.max_dd),int(r.resets),int(r.liquidations)] for r in stress.itertuples()],
      [0,92,198,294,397,458])
para("¹ Множитель применяется к комиссиям и проскальзыванию. Газ составляет 2 долл. за операцию. В каждом сценарии меняем один параметр. При горизонте семь дней портфель повторяет сделки стратегии с постоянными границами. При горизонте 28 дней фильтр подаёт больше сигналов, и шорт достигает порога ликвидации.",9.7)
sub("Вывод")
para("За 2025 год фильтр уступил правилу с постоянными границами по чистой прибыли. Максимальная просадка при этом уменьшилась на 0,020 процентного пункта. Вклад USDC принёс больше обеих стратегий. Итог относится к ETH и к ставкам funding за выбранный год при заданных издержках.")
sub("Что ограничивает сравнение")
para("В статье [1, табл. XXVI] для ETH приведены 10,03% APY, просадка −0,14% и семь ребалансировок с Binance funding. Для Hyperliquid опубликованы 18,25%. Наши 3,14% по постоянным границам получены за другой интервал, с отдельными spot и mark, часовым лагом и платным закрытием. Для оценки вклада фильтра служит парный эксперимент на одних данных.")
para("В модели используем цены и ставки funding Binance, а расходы на сделки задаём отдельно. Исполнимые котировки DEX, очередь заявок, скачки газа и маршрутизацию не моделируем. USDC и USDT оцениваем по одному доллару. При ликвидации движок списывает весь остаток счёта шорта, а точный момент продажи спота внутри часа по данным неизвестен. Для вклада Aave считаем доход по базовой ставке без кредитных потерь и отвязки USDC.")
sub("Источники и воспроизводимость")
para('[1] Krestenko et al. <link href="https://arxiv.org/abs/2605.05089" color="#14655B">Dynamic Collateral Control for Permissionless Spot–Perpetual Basis Trading</link>, 2026. Табл. VII–VIII, XXII–XXIII, XXVI. Лекции курса: Permissionless Spot–Perpetual Basis Trading; Modelling and Backtesting DeFi Strategies; Blockchain &amp; DeFi Data.',9)
para('[2] <link href="https://github.com/Logarithm-Labs/fractal-defi/tree/5a2812054f9fba669c6c829f9d8b4b9ed7cc0586" color="#14655B">Logarithm Labs, fractal-defi</link>, версия 1.4.0. [3] <link href="https://data.binance.vision/" color="#14655B">Binance Public Data</link>, месячные архивы ETHUSDT. [4] <link href="https://yields.llama.fi/chart/aa70268e-4b52-42bf-a116-608b370f9501" color="#14655B">DefiLlama Yields, Aave V3 Ethereum USDC</link>. Снимок данных, журнал сделок и параметры включены в проект.',9)
c.showPage()
c.save()

