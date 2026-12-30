"""The guide under each bot on the page: its rules in plain words, for someone still learning to read charts.

Every number comes from the settings and the bots' own code, at the slider's setting, so the guide follows along when something changes. Only the sentences are written here.
A new bot in view.BOTS needs its own entry in rules(); a test checks that."""
import math
from . import chance, dip, eager, ev, gold, limit, predict, side, solo, solofilter, stops
from .ev_wide import wide
from .strategy import fee, needed
MOVE, START = 20, 60000      # the made-up market in the examples: Bitcoin normally moves $20 a minute, and the target is $60,000

def c(p): return f"{round(100*p, 1):g}¢"
def usd(v): return f"${v:,.2f}" if round(v, 2) % 1 else f"${v:,.0f}"
def mins(r): return f"{r['max_minutes_left']:g} to {r['min_minutes_left']:g}"
def times(n): return f"{n:g} normal move" + ("" if n == 1 else "s")

def size(r):
    """The gap a rule asks for, in words."""
    a, b = r.get("min_gap_moves", 0), r["min_gap_dollars"]
    return f"at least {times(a)}, and never less than {usd(b)}" if a and b else f"at least {times(a)}" if a else f"at least {usd(b)}" if b else "of any size"

def win(p, stake): return usd(stake/p*(1-p-fee(p)))
def lose(p, stake): return usd(stake+stake/p*fee(p))

def example(r, left, price, stake, off=0):
    need = needed(r, MOVE, left); x = math.ceil(need)+5
    return (f"The target is {usd(START)} and Bitcoin has been moving about ${MOVE} a minute. With {left:g} minutes left, a normal move is about ${MOVE*math.sqrt(left):.0f}, and this bot needs a gap of {usd(math.ceil(need))}. "
            f"Bitcoin is at {usd(START+x)}{f' after taking off the {usd(off)}' if off else ''}, so the gap is {usd(x)}. That's enough. Up costs {c(price)}, which fits too, so it buys Up. If Bitcoin ends above the target it makes about {win(price, stake)}. If not, it loses about {lose(price, stake)}.")

def usual(rules, source, stake, most=1, off=0, then=None):
    """The bots that follow the main rule, the late rule, or both."""
    a, b = rules["main_rule"], rules["late_rule"]; on = [k for k, r in (("main", a), ("late", b)) if r["enabled"]]; steps = [["Which side", f"It looks at {source}. Above the target means Up, below means Down. It only ever buys the side Bitcoin is already on."]]
    if "main" in on: steps.append([f"{mins(a)} minutes left", f"It buys if the gap is {size(a)}, and that side costs less than {c(1/a['min_multiplier'])}. Then a win pays back more than {a['min_multiplier']:g} times the bet."])
    if "late" in on:
        cap = f"between {c(1/b['max_multiplier'])} and {c(most)}" if most < 1 else f"{c(1/b['max_multiplier'])} or more"
        steps.append([f"{mins(b)} minutes left", f"It buys if the gap is {size(b)}, and that side costs {cap}. These bets nearly always win, but each win is small, so one loss wipes out many wins."])
    steps.append(then or ["After buying", "It holds to the end. It never sells early, and it makes one bet per market."])
    r, left, p = (a, 9, .75) if "main" in on else (b, 4, .97); return dict(windows=[[x["max_minutes_left"], x["min_minutes_left"]] for x in (a, b) if x["enabled"]], steps=steps, example=example(r, left, p, stake, off) if on else "")

def rules(bot, cfg, level=None):
    """-> dict(idea, windows, steps, example, know), or None for a bot without a guide. level is the slider: 0 to 4, or None for where it is now."""
    stake = cfg["money"]["dollars_per_trade"]; off = cfg["price"]["robinhood_offset"]; robin = "Bitcoin's price on Robinhood" + (f", minus {usd(off)} because Robinhood usually reads a little high" if off else "")
    if bot == "main": return dict(usual(eager.rules(cfg, bot, level), robin, stake, off=off, then=["After buying", f"It checks once a minute how fast Bitcoin moved over the past {stops.OVER} minutes. If that speed would take Bitcoin over the target within a minute, it sells, to save part of the bet. If not, it holds to the end. It makes one bet per market, and it doesn't buy back in."] if stops.sells(cfg) else None), idea="Bitcoin is already clearly on one side of the target, and there isn't much time left to cross back. So it bets that Bitcoin stays there.", know="Most of its bets win, but a loss costs several times what a win makes. Winning often isn't enough by itself."+(" On past bets, about half of the ones it sold would have won, so a sale is not always right. Real bets that follow it don't sell." if stops.sells(cfg) else ""))
    if bot == "coinbase": return dict(usual(eager.rules(side.RULES, bot, level), "Bitcoin's price on Coinbase", side.STAKE), idea="The Main bot's idea, with Coinbase's price in place of Robinhood's. Coinbase is one of the 7 exchanges Kalshi's own price is made from.", know="Compare it with the Main bot to see whether Coinbase's price works better. These rules stay fixed if you change the Main bot's.")
    if bot == "middle": return dict(usual(eager.rules(side.RULES, bot, level), "the middle price of the 7 exchanges Kalshi uses. Line the prices up from low to high, and take the one in the middle", side.STAKE), idea="The Main bot's idea, with one price made from 7 exchanges. If one exchange is stuck or odd, it can't fool the bot.", know="It needs a fresh price from at least 5 of the 7, or it sits out. These rules stay fixed if you change the Main bot's.")
    if bot == "late98": return dict(usual(eager.rules(side.LATE_ONLY, bot, level), "Bitcoin's price on Robinhood", side.STAKE, most=side.TESTS[bot][4]), idea="It waits until the result looks nearly certain, then buys the likely winner, but only if there is still a little money left to make.", know="It rarely bets, because a nearly certain side usually costs 99¢ by then.")
    if bot == "limit":
        x = usual(eager.rules(limit.test_config(cfg), bot, level), robin, stake, then=["How it buys", f"It doesn't pay the asking price. It offers the best price buyers are offering now, and waits up to {cfg['limit_test']['wait_seconds']:g} seconds for someone to sell to it. If nobody does, there's no bet."])
        x["steps"].append(["After buying", "It holds to the end. It makes one try per market."]); r = eager.rules(limit.test_config(cfg), bot, level)["main_rule"]
        return dict(x, idea="The Main bot's idea, but it names its own price and waits, like making an offer in place of paying the sticker price.", example=f"With 9 minutes left and Bitcoin moving about ${MOVE} a minute, it needs a gap of {usd(math.ceil(needed(r, MOVE, 9)))}. The gap is big enough, and Up is for sale at 75¢ while the best buyer offers 74¢. It offers 74¢ too, behind the buyers already waiting. If it gets its turn in time, it saves 1¢ and Kalshi's fee.", know="Offers often fill just when the price is dropping, so the bets it gets can be worse than the ones it misses.")
    if bot == "dip":
        r, o = eager.rules(cfg, bot, level)["main_rule"], dip.settings(cfg); first, drop = .8, o["min_drop_cents"]/100
        return dict(idea="It picks a side like the Main bot does, then waits for that side to go on sale. A cheaper price means a bigger win.", windows=[[r["max_minutes_left"], dip.LAST]],
                    steps=[["Pick a side", f"With {mins(r)} minutes left, it looks at {robin}. It picks the side Bitcoin is on if the gap is {size(r)} and that side costs less than {c(1/r['min_multiplier'])}. It doesn't buy yet."], ["Wait for the dip", f"It buys when that side is at least {c(drop)} cheaper than when it was picked."],
                           ["Check it's still a good idea", f"Bitcoin must still be on the picked side, by at least {times(o['still_ahead_moves'])}." if o["still_ahead_moves"] else "Bitcoin must still be on the picked side."], ["If there is no dip", f"It gives up with {dip.LAST} minute left. No dip means no bet."], ["After buying", "It holds to the end. It never sells early, and it makes one bet per market."]],
                    example=f"It picks Up at {c(first)}. Bitcoin slips a little and Up falls to {c(first-drop)}, but Bitcoin is still clearly above the target, so it buys. A {usd(stake)} bet now makes about {win(first-drop, stake)} if it wins, up from {win(first, stake)}.", know="A price often drops because the pick is really going wrong. It also misses the easy winners, because those never get cheaper.")
    if bot == "chance":
        o = eager.edge(chance.settings(cfg), level); p = .75; e = o["min_edge_cents"]/100
        return dict(idea="It works out its own chance that Bitcoin wins from here, and buys only when the price is lower than that chance says it should be.", windows=[[14, .75]],
                    steps=[["When it looks", "Once a minute, from 14 minutes left to 1 minute left."], ["Its own chance", "It uses three things: how far Bitcoin is from the target on Coinbase, how much time is left, and Kalshi's own price."], ["Compare", f"It buys if its chance beats the price plus Kalshi's fee by at least {c(e)}. That difference is called the edge."], ["What it skips", f"Anything costing {o['min_price_cents']:g}¢ or less, and the side Bitcoin isn't on."], ["After buying", "It holds to the end. It never sells early, and it makes one bet per market."]],
                    example=f"Up costs {c(p)} and the fee is about {c(fee(p))}. With the {c(e)} edge on top, it only buys if it thinks Up has a chance of at least {100*(p+fee(p)+e):.1f}%.", know="Kalshi's price is already a good guess of the chance. If the bot's own chance is a little off, the edge isn't really there.")
    if bot == "solo":
        r = solo.RULE; o = solo.settings(cfg); looks = [str(n) for n in range(r["first"], r["last"]-1, -1)]; a = dict(min_gap_moves=r["ahead"], min_gap_dollars=0, min_minutes_left=r["last"], max_minutes_left=r["first"])
        return dict(idea="The Main bot's early rule by itself, with nothing you can change. That makes it a fair, long test of one rule.", windows=[[r["first"], r["last"]-.25]],
                    steps=[["When it looks", f"Only {len(looks)} times per market: with {', '.join(looks[:-1])} and {looks[-1]} minutes left."], ["Which side", "It looks at Bitcoin's price on Coinbase. Above the target means Up, below means Down."], ["The gap", f"It must be {size(a)}."], ["The price", f"That side must cost less than {c(r['most'])}, so a win pays back more than {1/r['most']:g} times the bet."], ["After buying", "It holds to the end. It never sells early, and it makes one bet per market."]],
                    example=example(a, 9, .75, o["dollars_per_trade"]), know="It can skip a market the Main bot buys, because it looks once a minute and the Main bot looks every few seconds. It also has no late rule.")
    if bot == "filter":
        r = solo.RULE; o = solofilter.settings(cfg); looks = [str(n) for n in range(r["first"], r["last"]-1, -1)]; a = dict(min_gap_moves=r["ahead"], min_gap_dollars=0, min_minutes_left=r["last"], max_minutes_left=r["first"]); p = .75
        return dict(idea="The Solo bot's rule finds a bet, then a second opinion decides whether it's worth its price.", windows=[[r["first"], r["last"]-.25]],
                    steps=[["Find a bet", f"It looks with {', '.join(looks[:-1])} and {looks[-1]} minutes left. Bitcoin on Coinbase must be {size(a)} from the target, and the side it's on must cost less than {c(r['most'])}."], ["Ask the filter, once", "The filter is a model that learned from past prices. It starts from Kalshi's price, then adjusts it for trends, for whether buyers or sellers are pushing harder, and for futures, options, Ethereum and Solana."],
                           ["Yes or no", "It buys if the filter's chance is higher than the price plus Kalshi's fee. If not, it leaves that market alone, even if the price gets better later."], ["Bets it turns down", "It writes those down too, with how they ended. If they do worse than the ones it bought, the filter works."], ["After buying", "It holds to the end. It never sells early, and it makes one bet per market."]],
                    example=f"With 9 minutes left, Up fits the Solo bot's rule and costs {c(p)}. The fee is about {c(fee(p))}, so the filter has to give Up a chance above {100*(p+fee(p)):.1f}%. At 79% it buys {usd(o['dollars_per_trade'])} of Up. At 74% it doesn't.", know="It bets less often than the Solo bot. The filter looked good on past markets, but it was found after many tries, so only new markets can show whether it works.")
    if bot == "gold":
        r = gold.RULE; o = gold.settings(cfg); looks = [str(n) for n in range(r["first"], r["last"]-1, -1)]; a = dict(min_gap_moves=r["ahead"], min_gap_dollars=0); need = needed(a, 1, 9); p = .75; x = need+.4
        return dict(idea="The Main bot's early rule, used on gold. If gold is already clearly on one side of its target and time is running out, it bets that gold stays there.", windows=[[r["first"], r["last"]-.25]],
                    steps=[["When it looks", f"Only {len(looks)} times per market: with {', '.join(looks[:-1])} and {looks[-1]} minutes left."], ["Which side", "It looks at Kalshi's own live gold price, the same one that decides the bet. At or above the target means Up, below means Down."], ["The gap", f"It must be {size(a)}, going by how much gold moved in the past hour."], ["The price", f"That side must cost less than {c(r['most'])}, so a win pays back more than {1/r['most']:g} times the bet."], ["After buying", "It holds to the end. It never sells early, and it makes one bet per market."], ["When gold is closed", "Gold pauses at weekends and for a while each day. Then the bot just waits."]],
                    example=f"The target is $3,500 and gold has been moving about $1 a minute. With 9 minutes left, a normal move is about {usd(need)}, and this bot needs a gap of {usd(need)}. Gold is at {usd(3500+x)}, so the gap is {usd(x)}. That's enough. Up costs {c(p)}, which fits too, so it buys Up. If gold ends above the target it makes about {win(p, o['dollars_per_trade'])}. If not, it loses about {lose(p, o['dollars_per_trade'])}.", know="On six weeks of past gold markets this rule came out about even, so this is a test and not a proven idea. Real bets can't follow it.")
    if bot == "predict":
        e = predict.EDGE; p = .6
        return dict(idea="It starts from Kalshi's price, corrects it a little for things Kalshi's price may miss, and buys when a side looks too cheap.", windows=[[14, .75]],
                    steps=[["When it looks", "Once a minute, from 14 minutes left to 1 minute left."], ["Its own chance", "It takes Kalshi's price and adjusts it for how far Bitcoin is from the target, and for small differences between Coinbase, Bitstamp and Kalshi's own Bitcoin price."], ["Compare", f"It buys the better side if its chance beats the price plus Kalshi's fee by at least {c(e)}."], ["Either side", "It may buy the side Bitcoin isn't on, if that side is too cheap."], ["After buying", "It holds to the end. It never sells early, and it makes one bet per market."]],
                    example=f"Down costs {c(p)} and the fee is about {c(fee(p))}. With the {c(e)} edge on top, it only buys if it thinks Down has a chance of at least {100*(p+fee(p)+e):.1f}%.", know="It buys cheaper sides than the Main bot, so it loses more often, but each win pays more. Judge it by profit, not by how often it wins.")
    if bot in ("ev", "wide"):
        x = ev if bot == "ev" else wide; r, o = x.RULE, x.settings(cfg); f = .602; p = x.offer_at(f); q = x.offer_at(1-f)
        return dict(idea=("" if x is ev else "The Positive EV bot with one change: it offers further under the fair price. ")+"It doesn't guess where Bitcoin is going. It tries to buy a little under the fair price, by making an offer and letting someone sell to it.", windows=[[r["first"], r["last"]]],
                    steps=[["The fair price", "It sits between the best buyer's and the best seller's price on Kalshi."], ["Two offers", f"With {r['first']} to {r['last']} minutes left, it offers at least {c(r['edge'])} under the fair price, once on Up and once on Down, about {usd(o['dollars_per_trade'])} each. It only offers between {c(r['low'])} and {c(r['high'])}."], ["Only when it's calm", f"If Bitcoin moves as far in {r['over']} seconds as it normally does in {r['jump']:g} minute{'' if r['jump'] == 1 else 's'}, it takes both offers down and waits until {r['wait']} seconds after things calm down."], ["No fee", "Kalshi charges a fee for taking a price right away, not for waiting with an offer."], ["After buying", "It holds to the end. It makes at most one bet on each side per market."]],
                    example=f"The fair price of Up is {c(f)}, so Down is worth {c(1-f)}. It offers {c(p)} for Up and {c(q)} for Down. If both are bought, the pair cost {c(p+q)} and always pays back $1, because one side has to win.", know="Often only one side gets bought, and it's usually the one that is falling. That is the risk it is testing."+("" if x is ev else " Compared with the Positive EV bot, it gets fewer bets, but each one is cheaper. Which matters more is what the two are testing."))
