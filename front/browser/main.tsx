import { render } from "preact";
import { INTERFACE } from "../shared/api";
import { App, type Edition } from "../shared/App";

const browser: Edition = {
  elsewhere: "in the current version",
  // This page came from the server, so a new server has a newer page.
  isOld: (now, first) => now.interface !== INTERFACE || now.server !== first.server,
  old: (
    <>
      The game was updated. Reload the page.{" "}
      <button type="button" onClick={() => location.reload()}>
        Reload
      </button>
    </>
  ),
};

render(<App edition={browser} />, document.getElementById("app")!);
