# Deploy AI Game Master

The app runs on [Fly.io](https://fly.io) in Stockholm (see [D-013](decisions/D-013-host-fly-io.md)). Everything Fly needs is already in the repository:

- [`fly.toml`](../fly.toml) runs one always-on machine (`shared-cpu-1x`, 512 MB) in `arn`, builds the `Dockerfile`, mounts a 1 GB volume at `/data` for campaigns, forces HTTPS and checks `/healthz`.
- [`deploy/aigm.toml`](../deploy/aigm.toml) picks the models and their prices. It is built into the image, and `fly.toml` points `AIGM_CONFIG` at it. To change a model or a price, edit that file and push to `main`.

You only add the secrets: the password and the API key.

## Cost

Choose the **Free** plan (pay as you go). Fly gives a **$5 monthly usage credit**. One small machine plus a 1 GB volume should fit inside it, but **usage above $5 is charged to your card**. Check *Billing* in the Fly dashboard after the first month. The model provider (Anthropic) bills separately for each turn you play.

## Before you start

Get these ready and save them in your password manager:

1. **Login password** (`AIGM_PASSWORD`): the password you will type to play. Let the password manager generate it.
2. **Signing key** (`AIGM_SECRET_KEY`): a separate, long random value from the password manager, at least 32 characters. You never type it. The app uses it to sign login sessions.
3. **Anthropic API key** (`ANTHROPIC_API_KEY`): create one at console.anthropic.com under *API keys*. Every role in `deploy/aigm.toml` uses Anthropic, so you don't need an OpenAI key.

## First deploy from the Fly dashboard

1. Sign up at fly.io, choose the Free plan and add a payment card. Fly requires a card even for usage covered by the credit.
2. In the dashboard, choose **Launch an App** and connect GitHub when asked. Give Fly access to the `ai-gm` repository only.
3. Choose the `ai-gm` repository and the `main` branch. Fly reads `fly.toml` from the repository. If it shows settings, check that the region is **Stockholm (arn)** and the machine is **shared-cpu-1x, 512 MB**. If the name `ai-gm` is taken, pick another name. Your app's address will use the name you pick. **If you pick another name**, have an agent change `app = "ai-gm"` in `fly.toml` to that name and merge it before you rely on automatic deploys, so later deploys go to your app and not to one called `ai-gm`.
4. Before you deploy, find **Secrets** (sometimes called *Environment variables*) on the launch page. Add the three secrets from *Before you start*: `AIGM_PASSWORD`, `AIGM_SECRET_KEY` and `ANTHROPIC_API_KEY`. If the launch page has no secrets section, deploy anyway. The first start fails with "Set AIGM_PASSWORD" in the logs. Then open the app in the dashboard, go to **Secrets**, add the three secrets and choose **Deploy** (or **Restart**).
5. Deploy. The first build takes a few minutes. Fly creates the `aigm_data` volume from `fly.toml` on the first deploy.
6. Open the app's **Machines** page. There should be **one** machine with the `aigm_data` volume attached. If Fly made two, destroy the one without a volume. Two machines would cost more, and each would keep different campaigns.
7. Open `https://<your-app-name>.fly.dev`, sign in with your password and start a campaign.
8. Turn on **automatic deploys** in the app's GitHub or deploy settings if the launch didn't turn them on. After that, every merge to `main` redeploys. Campaigns on the volume are kept.

### Check that the volume works

Open **Logs** (in the app's *Monitoring* section) after the first deploy:

- If you see `AI Game Master cannot write to /data as uid 10001`, the volume isn't writable. Check step 6: the machine must have the `aigm_data` volume attached at `/data`. Then restart the machine. If the message stays, open an issue labelled `needs:human` and paste the log lines.
- If campaigns disappear after a redeploy, the machine has no volume. Check step 6.

## If the dashboard doesn't offer a step

Fly changes its dashboard often. If a step above isn't available, run that step once from a terminal on your own computer. Install `flyctl` from fly.io/docs/flyctl/install, sign in with `fly auth login`, then run these commands in a folder holding a checkout of this repository:

| Step | Command |
| --- | --- |
| Create the app (replace `ai-gm` if you chose another name). `--save` writes the name into your local `fly.toml`, so the commands below target this app. If the name differs from `ai-gm`, also get that `fly.toml` change merged into the repository (step 3 above). | `fly apps create ai-gm --save` |
| Set the secrets (it asks for each value, so they never appear in your shell history) | `fly secrets import`, then type `AIGM_PASSWORD=...`, `AIGM_SECRET_KEY=...` and `ANTHROPIC_API_KEY=...` on separate lines, then press Ctrl-D |
| Create the volume, if the deploy didn't | `fly volumes create aigm_data --region arn --size 1` |
| Deploy | `fly deploy --ha=false` |
| Keep only one machine | `fly scale count 1` |

## Change the login password

In the Fly dashboard, open the app's **Secrets**. Replace `AIGM_PASSWORD` with a new password and `AIGM_SECRET_KEY` with a fresh random value, then deploy or restart. Changing the signing key signs out existing sessions. Sign in again with the new password. Campaigns stay on the volume.

## Turn on developer notes (F1)

Developer notes let you press **F1** (or choose **Write a note** in the settings menu on a phone) while playing. The game takes a picture of the page, you write a line, and **Send note** saves both in the private repository `andreaswet/ai-gm-devnotes` with the turn and recent errors. Then ask Claude to "process new notes". See [D-188](decisions/D-188-developer-notes-from-the-game.md).

1. On GitHub, open **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Name it `ai-gm devnotes`. Under **Repository access**, choose **Only select repositories** and pick `ai-gm-devnotes` only.
3. Under **Permissions → Repository permissions**, set **Contents** to **Read and write**. Leave everything else as it is. Generate the token and copy it.
4. In the Fly dashboard, open the app's **Secrets**, add `AIGM_DEVNOTES_TOKEN` with the token as its value, and deploy or restart.

`fly.toml` already names the notes repository in `AIGM_DEVNOTES_REPO`. To turn notes off, delete the `AIGM_DEVNOTES_TOKEN` secret. Keep the notes repository private: pictures of play show published setting content.

## Backups

There are two kinds, and neither needs any setup ([D-406](decisions/D-406-backups-of-the-campaigns.md)).

- **The game's own copies.** To bring a campaign back, open **Packs and storage** in the settings menu, find **Backups**, choose a copy and press **Restore as a new campaign**. The campaign you have now is never changed.
- **Fly's daily copy of the whole disk**, kept 5 days. Use it if the disk itself is lost, or for packs and portraits. After `fly auth login`, with `YOUR_APP` and the IDs replaced:
  1. `fly volumes list -a YOUR_APP` shows the volume, and `fly volumes snapshots list VOL_ID` shows its copies.
  2. `fly volumes create aigm_data --snapshot-id SNAPSHOT_ID --size 1 --region arn -a YOUR_APP` makes a new volume from one. Use at least the old volume's size.
  3. Ask an agent to help attach it. A machine keeps its old volume until it is replaced, and there must still be only one machine.

To keep Fly's copies longer, run `fly volumes update VOL_ID --snapshot-retention 30 -a YOUR_APP` (1 to 60 days). It applies to new copies only.

[Fly.io snapshot guide](https://docs.fly.io/volumes/snapshots)

## Increase storage when the app warns

After you sign in, **Packs and storage** in the settings menu shows used and available space on the volume. By default, the app warns above 80% used and pauses new turns below 5% free. To change either threshold, add the optional `[storage]` settings from [the example config](../deploy/aigm.example.toml) to `deploy/aigm.toml` and redeploy.

To make the existing volume bigger, run these commands after `fly auth login`. Replace `YOUR_APP` with the app's name and `VOL_ID` with the ID of the attached `aigm_data` volume.

1. Run `fly volumes list -a YOUR_APP` to find the volume ID and current size.
2. Run `fly volumes extend VOL_ID --size 2 -a YOUR_APP` to grow a 1 GB volume to 2 GB. Set `--size` to the new total in GB. Fly bills for the larger volume and only allows increases.
3. If Fly asks for a restart, restart the attached Machine from the app's **Machines** page. Reload **Packs and storage** to check the available space and retry any paused turn.

[Fly.io volume management guide](https://docs.fly.io/volumes/volume-manage#extend-a-volume)

## Other hosts

The `Dockerfile` works on other container hosts too. Mount a persistent volume at `/data`. The container gives the app user (uid and gid `10001`) ownership of that folder at startup, then drops root. Set the variables below. If you copy in existing campaigns, the app user must be able to write those files too.

| Variable | What to set |
| --- | --- |
| `AIGM_DATA_DIR` | `/data`. The app defaults to `./data` outside the container. |
| `AIGM_CONFIG` | `/app/deploy/aigm.toml` to use the committed models. Or copy [`deploy/aigm.example.toml`](../deploy/aigm.example.toml) to the volume and point this at that copy. |
| `AIGM_PASSWORD` | The login password. Set it as a secret. |
| `AIGM_SECRET_KEY` | A separate long random value that signs login sessions. Set it as a secret. |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | The key for each provider your config uses. Set them as secrets. |
| `PORT` | The port your host assigns, if it assigns one. The default is `8000`. |

## The desktop app for Windows (D-428)

Make it on any computer with Node 22.12 or newer, then zip the folder it names:

```bash
(cd front && npm ci && cd app && npm ci && npm run pack)
```

Send players the zip and their invitation link. They unpack the whole folder, open **AI Game
Master** in it and paste the link. Windows warns the first time, since the app isn't signed:
**More info**, then **Run anyway**. On some computers with Windows 11 there is no **Run anyway**:
Smart App Control blocks every app it doesn't know, and can't make an exception for one. Those
players use the browser version until the app is signed. For a newer version they close the app
and replace the folder; the server, the sign-in
and the window's size are kept elsewhere.
