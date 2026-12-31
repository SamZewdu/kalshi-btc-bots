# Moving the bots to an always-on server

Practice bets only. No Kalshi login goes on the server. Only Sam can open the page, from any of Sam's devices.

**How it fits together:** a small DigitalOcean server runs the bots. Tailscale, a private connection between Sam's own devices, is the only way to reach it: nothing is open to the internet. The server looks at the private GitHub repository every minute, tests any new version, and starts it. If the new one doesn't stay up, the old one comes back.

## For now: on Sam's Mac

DigitalOcean is on hold (28 Dec 2026), so the Mac does the server's job while it's open and awake. `bot/mac.py` runs the bots in the background, restarts them, picks up new versions committed in this folder once their tests pass, and opens the page to Sam's own devices through Tailscale.

- **On:** stop any bots in Terminal, then `.venv/bin/python -m bot.mac install`
- **Off, and undo everything:** `.venv/bin/python -m bot.mac remove`. Do this before the server takes over.
- **Check on it:** `.venv/bin/python -m bot.mac status`

**Backup of the bets:** once an hour the Mac saves the bots' bets, sliders and finished markets' prices to the `bets-backup` branch of this private repository. Every hourly version is kept. Sam's real trades and Obsidian pages aren't in it. The bots only ever run `main`, so these copies can't change them.

To get the bets back, from the project folder (this puts them in a new folder, `restored`):

```bash
git fetch origin bets-backup && mkdir -p restored && git archive FETCH_HEAD | tar x -C restored
```

## Real bets on Sam's Kalshi account

`bot/real_money.py` copies the bets of one bot, chosen on the page's Real tab, to Sam's own Kalshi account. It is off until Sam connects the account and switches it on there. It runs on the Mac only, never on the server.

- **The key** and the list of real bets are in `~/.kalshi-bots`, outside this folder, so they are never copied to GitHub or into a backup. Kalshi only has the public half. To cut the bots off completely, delete the key on Kalshi's website.
- **Another account:** "Use a different account" on the Real tab switches real bets off, deletes the key here and puts that account's bets and limits away in `~/.kalshi-bots/before-<date>`. It refuses while a real bet is open. Someone who already has a Kalshi key can paste it instead of making a new one.
- **Polymarket key (optional):** pasted on the same tab, kept in `~/.kalshi-bots/polymarket.json`. `bot/polymarket.py` only reads the balance with it, and has no code that could place a bet.
- **Bet size and daily loss stop** are percentages of the Kalshi portfolio (balance plus open bets), set on the Real tab. The bet follows the portfolio as it is now. The stop follows what it was when the day began plus any money added since, by Kalshi's own list of deposits. Winning or losing doesn't move it. "Reset today's loss" on the Real tab sets the day's count back to $0 and works the stop out from the balance at that moment. The total loss limit isn't reset by it. Until both are saved there, the dollars under `real_money` in `config.yaml` count.
- **Total loss limit:** also on the Real tab, 50% unless changed there. Real bets stop before another loss could take them further than that below their best point, counting open bets as lost, and stay stopped until the button there starts it again. Each result counts as a share of the portfolio at the time, so deposits and withdrawals change nothing. It counts bets made since 29 December 2026.
- **Selling early:** when the Main bot sells its bet early, the real copy of that bet is sold too, in one try, for at most 5 cents a contract less than the bot saw (`sell_early` and `sell_worse_cents`). It never sells contracts Sam bought by hand and never buys back in. Whatever isn't sold is held to the end. With the switch off or `STOP` on, nothing is sold. Bets copied from other bots hold to the end.
- **Other settings** are under `real_money` in `config.yaml`, such as how much worse a price it accepts.
- **Stop:** Switch off on the Real tab, or a file named `STOP` in this folder, which stops every bot. Bets already placed stay open until their market closes.
- **Money for crypto:** Kalshi keeps it apart from the rest of the balance, and deposits land in another part. With "Keep the whole balance ready" switched on (Real tab), the bots check every minute and move everything to the crypto part. Money only moves inside Sam's own account and only in that direction. Off until Sam switches it on, and `STOP` pauses it. By hand: https://kalshi.com/account/exchange-indexes. Kalshi's own automatic setting only moves $100 or more.
- **A lost answer** is looked up at Kalshi, never sent again. Only the project folder that connected can bet, so a test copy can't.

## Order of work for the server

1. **Repository (done).** The private repository `SamZewdu/kalshi-bots`. Past bets, real trades and Obsidian pages stay out of it.
2. **Free price check (done).** All prices loaded from a GitHub computer. DigitalOcean's addresses differ, so step 6 checks again.
3. **Tailscale (Sam).** Make a free account at https://login.tailscale.com/start, then install the app on this Mac and the phone and sign in on both. On the admin site's DNS page, select Enable HTTPS. This puts the server's name (`bots.something.ts.net`) in a public list, but the page still opens only for Sam.
4. **Server (Sam).** On DigitalOcean: Create > Droplets, a US region, Ubuntu 24.04, Basic > Regular, 1 GB ($6 a month), weekly backups on (20% more), Password sign-in. Sam keeps the password.
5. **Join them (Sam).** Open the server's Console on the DigitalOcean site and run these two lines. The second prints a link to open and approve.
   - `curl -fsSL https://tailscale.com/install.sh | sh`
   - `tailscale up --ssh --hostname=bots`
   - Then on Tailscale's Machines page, open the menu beside `bots` and choose Disable Key Expiry. Otherwise it disconnects after 180 days.
6. **Set up the server (Claude, from this Mac).** Copy `deploy/setup.sh` over and run it: `scp deploy/setup.sh root@bots:` then `ssh root@bots bash setup.sh`. No login key is needed on the Mac: Tailscale checks who it is, and may ask Sam to approve in the browser. The first run prints the server's own key: add it to the repository as a read-only deploy key (ask Sam first), then run it again. It stops if Kalshi, Robinhood or Coinbase is blocked. In that case delete the server.
7. **Switch over.** Sam stops the bots in Terminal with Ctrl+C. Then `bash deploy/move_data.sh bots` copies all past bets and starts the bots on the server. Don't start them on the Mac again, or there will be two sets of results.

## Afterwards

- **To open the page:** `https://bots.something.ts.net` with Tailscale on. On a phone: Share > Add to Home Screen.
- **To update the bots or the page:** commit and push to `main`. It's live in a few minutes. The bottom of the page says when it last updated, or why an update was refused.
- **Obsidian:** the bots write their pages on the server from now on, so the ones on the Mac stop changing. "Download a backup" at the bottom of the page has the latest pages and every bet.
- **Settings:** `config.yaml` is changed through the repository too.
- **Logs:** `ssh root@bots journalctl -u bots -n 50`
- **Locked out?** DigitalOcean's Recovery Console still works with the password.
