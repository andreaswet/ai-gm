import { render } from "preact";
import { useState } from "preact/hooks";
import { INTERFACE } from "../../shared/api";
import { App } from "../../shared/App";
import { bridge } from "./bridge";
import { Connect } from "./Connect";

function Desktop({ first }: { first: string | null }) {
  const [server, setServer] = useState(first);
  const [asking, setAsking] = useState(first === null);

  async function connected(text: string) {
    // The shared screens sign in with a key in the page's address, as in the browser.
    const key = /#key=\S+/.exec(text);
    history.replaceState(null, "", key ? key[0] : "#/");
    setServer(await bridge.server());
    setAsking(false);
  }

  if (asking || server === null) {
    return <Connect server={server} onBack={() => setAsking(false)} onConnected={connected} />;
  }
  return (
    <App
      edition={{
        elsewhere: "in the browser",
        // The app has its own copy of the screens, so only a newer interface matters (D-408).
        isOld: (now) => now.interface > INTERFACE,
        old: (
          <>
            This app is older than the server, so some things may not work.{" "}
            <a class="action" href="/play">
              Play in the browser
            </a>
          </>
        ),
        server: {
          host: new URL(server).host,
          change: () => setAsking(true),
          forget: bridge.forget,
        },
      }}
    />
  );
}

const first = await bridge.server();
render(<Desktop first={first} />, document.getElementById("app")!);
