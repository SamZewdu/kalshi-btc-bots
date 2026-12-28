# Moving the bots to an always-on server

Practice bets only. No Kalshi login goes on the server. Only Sam can open the page, from any of Sam's devices.

**How it fits together:** a small DigitalOcean server runs the bots. Cloudflare gives them a web address and asks Sam to sign in with a code sent by email. The server looks at the private GitHub repository every minute, tests any new version, and starts it. If the new one doesn't stay up, the old one comes back.

## Order of work

1. **Repository (done).** The private repository `SamZewdu/kalshi-bots`. Past bets, real trades and Obsidian pages stay out of it.
2. **Free price check (Claude).** Run the "Do the prices load from a cloud computer?" workflow on GitHub. It's a hint, not proof, because DigitalOcean's addresses differ.
3. **Server (Sam).** On DigitalOcean: Create > Droplets, Ubuntu 24.04, a US region, Basic > Regular, 1 GB ($6 a month), weekly backups on (20% more), and this Mac's SSH key.
4. **Set up the server (Claude).** Copy `deploy/setup.sh` over and run it. The first run prints a key: add it to the repository as a read-only deploy key, then run it again. It stops if Kalshi, Robinhood or Coinbase is blocked. In that case delete the server; it's billed by the second.
5. **Web address and sign-in (Sam, on Cloudflare).**
   - Get a web address in Cloudflare, or move one there.
   - Networking > Tunnels > Create Tunnel. Keep its token for step 6.
   - Zero Trust > Access controls > Applications > Create new application > Self-hosted and private. Add the address, and a policy that allows only Sam's email. Do this **before** the next line.
   - Back in the tunnel: Routes > Add route > Published application. Pick the address, with service URL `http://localhost:8080`.
   - Give Claude the address, the team name and the application's AUD tag (Additional settings). None of these is a secret.
6. **Connect (Sam).** `ssh -t root@SERVER connect-cloudflare`, then paste the token.
7. **Switch over.** Sam stops the bots in Terminal with Ctrl+C. Then `bash deploy/move_data.sh SERVER` copies all past bets and starts the bots on the server. Don't start them on the Mac again, or there will be two sets of results.

## Afterwards

- **To update the bots or the page:** commit and push to `main`. It's live in a few minutes. The bottom of the page says when it last updated, or why an update was refused.
- **On a phone:** open the address, then Share > Add to Home Screen.
- **Obsidian:** the bots write their pages on the server from now on, so the ones on the Mac stop changing. "Download a backup" at the bottom of the page has the latest pages and every bet.
- **Settings:** `config.yaml` is changed through the repository too.
- **Logs:** `ssh root@SERVER journalctl -u bots -n 50`
