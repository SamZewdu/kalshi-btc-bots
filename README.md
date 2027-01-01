# Kalshi Bitcoin 15-minute bots

Bots that watch Kalshi's "will Bitcoin be up or down in 15 minutes" markets and bet by simple rules. A page in your browser shows live prices, every bet and how each bot is doing.

**They start with no real money.** Every bot bets on paper, at prices that were really on offer. Real bets stay off until you connect your own Kalshi account and switch them on yourself.

> **Read this first.** None of these bots has proven that it makes money, and several lose. In our tests on past markets the best rules came out only a little ahead, and past results don't carry over to new markets. Only bet what you can afford to lose. This isn't financial advice.

## 1. Start the bots

You need a Mac and an internet connection. Nothing else has to be installed first.

1. Open the Terminal app, paste this line and press Return:

   ```bash
   cd ~ && curl -L https://github.com/SamZewdu/kalshi-btc-bots/archive/refs/heads/main.tar.gz | tar xz && ./kalshi-btc-bots-main/Start.command
   ```

2. Wait a few minutes. The first start downloads what the bots need into that same folder.
3. The page opens by itself at http://localhost:8777. Keep the Terminal window open while the bots run.

**From then on it's one click:** open the `kalshi-btc-bots-main` folder in your home folder and double-click `Start.command`.

**To stop the bots,** press Ctrl+C in that window, or close it. They also pause while the Mac sleeps, so keep a laptop open and plugged in.

<details><summary>If you downloaded the ZIP instead</summary>

macOS blocks `Start.command` the first time, because it came from the internet. Double-click it once, then open System Settings > Privacy & Security, scroll down and choose Open Anyway.
</details>

Let them run for a while before using real money. The Bots tab shows how each bot is doing. Click one to see its rules in plain words.

**What you'll see:** the main view fits one screen: Bitcoin against the target, what your rules say to do, and the AI suggestion. Click a thin line on the graph to see whose price it is. Four buttons add lines for learning to read a chart: the past hour's high and low, the 9 and 21 minute averages, VWAP, and ceilings and floors (recent highs and lows where the price turned). No bot uses them. Every other number is in the Data tab.

On paper, each bot has its own account. It starts with $10, bets 10% of what it has, and is topped back up to $10 when it falls below. Top-ups aren't counted as profit. Green arrows are bets that won and red ones lost. Four bots that did badly for us are hidden but still run, and a button shows them. The Polymarket bot makes the Main bot's bets at Polymarket's prices, on paper only, so you can compare the two sites. The amounts and the hidden bots are settings in `config.yaml`.

## 2. Add your Kalshi account

You need your own [Kalshi](https://kalshi.com) account, with money in it. Kalshi decides who can use it and where.

1. On the bots' page, open the **Real** tab and click **Make a key**. It has two halves. The private half stays on your Mac, in a hidden folder called `.kalshi-bots`, and is never shown.
2. Click **Copy it** to copy the public half.
3. Open [your Kalshi profile page](https://kalshi.com/account/profile), find **API Keys** and choose **Create New API Key**. Paste what you copied as your own public key. If Kalshi asks what the key may do, allow reading and trading. Allow transfers too only if you want the bots to keep your whole balance ready for Bitcoin bets (step 3).
4. Kalshi shows a **Key ID**. Paste it on the Real tab and click **Connect**.

Connecting only reads your balance. It doesn't place a bet.

**Already have a Kalshi key?** Click **I already have a Kalshi key** on the same tab, and paste its Key ID and the private key file Kalshi gave you.

**To change to another account,** click **Use a different account**. That switches real bets off, deletes the key from your Mac and puts the old account's bets and limits away, so the new one starts fresh. It waits until no real bet is open.

**Your keys stay on your Mac.** Everyone who runs the bots uses their own account and their own keys, and nothing is sent to us.

**Never share the private half,** and never put it in a GitHub issue or a message. If you think someone has it, delete the key on Kalshi's website, which cuts the bots off at once.

### Polymarket (optional)

You can also connect a [Polymarket US](https://polymarket.us) account. For now that only shows your balance on the page: these bots place no real bets on Polymarket.

1. Make an account in the Polymarket US app and finish its identity check.
2. Go to [polymarket.us/developer](https://polymarket.us/developer), sign in the same way as in the app, and choose **Create API Key**.
3. Paste the **Key ID** and the **Secret Key** under "Your Polymarket account" on the Real tab, and click **Connect**. Polymarket shows the Secret Key only once.

That key could place bets if someone else had it, so keep it as private as the Kalshi one. You can delete it at polymarket.us/developer.

## 3. Start betting

All of this is on the **Real** tab.

1. **Move money to the crypto part of your Kalshi balance.** Kalshi keeps it apart from the rest: https://kalshi.com/account/exchange-indexes. Or click **Keep the whole balance ready**, and it moves everything there now and after each deposit.
2. **Pick the bot to follow.** Your account copies that bot's bets and no others.
3. **Set your limits and click Save:** the size of each bet, the loss that stops betting for the day, and the loss that stops it until you restart it. All three are percentages of what you have at Kalshi. Start small. If you skip this, it bets $5 at a time and stops for the day before losing more than $25, with no limit on the total. Money you add during the day raises that day's stop too. **Reset today's loss** starts the day's count again, so it can then lose that much once more.
4. **Click Switch on.** From that moment it bets real money, without asking you each time.

**To stop,** click **Switch off**. Bets already placed stay open until their market closes, unless the bot you follow sells early.

**To sell before the end,** every bot's card has two switches with their own levels. **Cash out** takes a profit, and **Sell early** saves part of a losing bet. Real bets sell when the bot they follow sells.

## Change the rules

- The sliders on the page make a bot more careful or more eager. Real bets pause while the bot they follow is set more eager than Normal.
- Everything else is in `config.yaml`, with a note next to each setting. Open it in TextEdit, change a number and save. The bots pick it up within seconds.

## If something goes wrong

- **"The bots are already running":** another window has them open. Close that one first.
- **The page doesn't open:** wait a minute, then go to http://localhost:8777 yourself.
- **It says "Not connected" after you moved or copied the folder:** only the folder that connected can bet, so two copies never bet at once. Paste the same Key ID on the Real tab again to connect the new one.
- **Updating:** your bets are in the `data` folder and your settings in `config.yaml`. Copy both into the new version's folder.

## What's in here

`bot/` has the bots and their page, `study/` and `research/` have the tests on past markets, and `tests/` checks the code. `SETUP.md` and `deploy/` are the owner's notes for running the bots on a server, and you don't need them. The `bets-backup` branch has our own bots' paper bets up to the day it was copied.
