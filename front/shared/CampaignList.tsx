import type { CampaignRow } from "./api";
import { Heading } from "./Heading";

interface Props {
  rows: CampaignRow[];
  owner: boolean;
  elsewhere: string;
}

export function CampaignList({ rows, owner, elsewhere }: Props) {
  return (
    <main class="page">
      <Heading>Your campaigns</Heading>
      {rows.length > 0 ? (
        <ul class="rows">
          {rows.map((row) => (
            <li key={row.id}>
              <a href={`#/c/${encodeURIComponent(row.id)}`}>
                <strong>{row.id.replaceAll("-", " ")}</strong>
                <span class="muted">{row.note}</span>
              </a>
            </li>
          ))}
        </ul>
      ) : owner ? (
        <>
          <p>There are no campaigns yet.</p>
          <p>
            <a class="action" href="/">
              Start one {elsewhere}
            </a>
          </p>
        </>
      ) : (
        <p>You have no seat in a campaign yet. Ask the owner of this server for one.</p>
      )}
    </main>
  );
}
