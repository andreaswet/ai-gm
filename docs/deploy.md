# Deploy AI Game Master

The container can build now. Starting it requires the web app from [#23](https://github.com/andreaswet/ai-gm/issues/23).

1. In your hosting dashboard, connect this GitHub repository and choose `main` as the branch to deploy. Choose the `Dockerfile` in the repository root as the build method.
2. Attach a writable **persistent volume** at `/data`. This is the disk that keeps campaigns when the app restarts or redeploys. On startup, the container gives the app user ownership of the volume folder if needed, then runs the app as user ID and group ID `10001`. If your host blocks that ownership change or requires a non-root startup user, use the host's settings to grant `10001` access to the volume. The app stops with a message in the host's logs if it still cannot write to the folder. If you copy in existing campaigns, make sure the app user can write to those files too.
3. Copy [`deploy/aigm.example.toml`](../deploy/aigm.example.toml) to `/data/aigm.toml` on that volume using your host's file tools. Replace the placeholder model IDs and enter the current input and output prices in US dollars per million tokens. Keep credentials in the host's secret settings.
4. Set the environment variables below in the hosting dashboard, then deploy. Enable HTTPS for the public URL. If the host asks for a health check path, enter `/healthz`.

| Variable | What to set |
| --- | --- |
| `AIGM_DATA_DIR` | `/data` on the host. The app defaults to `./data` outside the container. |
| `AIGM_CONFIG` | `/data/aigm.toml` if you followed step 3. The app defaults to `aigm.toml` in its working directory. |
| `AIGM_PASSWORD` | The password you will type to play. Generate and save it with a password manager. Set it as a secret. |
| `AIGM_SECRET_KEY` | A separate long, random value generated with a password manager. The app uses it to sign login sessions. Set it as a secret. |
| `OPENAI_API_KEY` | Your OpenAI key if any role uses an OpenAI model. Set it as a secret. |
| `ANTHROPIC_API_KEY` | Your Anthropic key if any role uses an Anthropic model. Set it as a secret. |
| `PORT` | Use the port assigned by your host if it supplies one. The default is `8000`. |

## Change the login password

In the hosting dashboard, replace `AIGM_PASSWORD` with a new password and replace `AIGM_SECRET_KEY` with a fresh random value. Save both changes and restart or redeploy the app. Changing the secret key signs out existing sessions. Open the app over HTTPS and sign in with the new password. Keep the same `/data` volume to retain your campaigns.
