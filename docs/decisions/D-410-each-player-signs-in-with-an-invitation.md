# D-410 · Each player signs in with an invitation, and controls their own heroes

**Date:** 2026-12-28

**Supersedes in part:** D-012, for the new screens: one player with one password. Andreas keeps signing in with that password.

**Decision:** The server knows who sends each request before the new screens are built (#1295).
- **The owner** is whoever has the server's password: today, Andreas. The owner sees every campaign, may act for any hero, and is the only one who can invite players, give seats and take back a turn.
- **A player signs in with an invitation:** a long random key that the owner gives them, as a link or a text to paste. No e-mail address and no password to choose or forget. It works on every device they use. The server keeps only the key's hash, so a lost key is replaced, and that signs out every device that used the old one.
- **A seat** says which heroes a player controls in a campaign. A hero has at most one player. A player with a seat but no hero only watches. Without a seat, the campaign doesn't exist for them.
- **The server checks every action.** A player acts only for their own heroes; in a fight, only on that hero's turn. Words about somebody else's hero roll nothing for that hero. A waiting roll says whose pick it is (`Choice.heroes`), and only that hero's player may settle it, such as a parry when a foe hits them on another hero's turn, or a guardian drawing a blow onto themselves. Going on without choosing answers for that hero only: the others are still asked, such as for their own dodge, or their marks at the end of a session.
- **Nobody spends what is another player's hero's.** An action that names another hero to pay for it is refused before any dice: their turn to help in a fight, their initiative card in a swap, their WP for a spell or to send in their animal companion, or one of their rituals for the day. Each game lists these in `asks`. Asking that player for a yes comes later. What reaches the whole party stays allowed, whoever starts it: travelling, resting and the rations it eats, a new day's rolls, sneaking together, a sea-fight round's orders, and naming someone to find the way or tend a wound, which rolls for them but costs them nothing up front. So a player can still send the party on its way without the others agreeing. Comparing everyone's sheet before and after was tried and dropped, since it refused all of those.
- **A turn stores which heroes its sender had,** so it replays the same way (golden rule 3). This is a new column in the campaign file, version 10. Files of versions 8 and 9 gain it when opened. An older copy of the game can't open a version 10 file.
- **Players get the data interface (D-408) and the pictures it points at,** not today's pages, which show everything and are for the owner. A player can load any portrait or board picture of a campaign they sit in, if they know its address.
- **Wrong passwords and keys count against one limit,** five a minute for the whole server. A good key doesn't clear the count, so a player can't use theirs to guess the owner's password.
- **Where:** `players.json` in the data directory, not in the campaign files: campaigns can be copied without it, and a restored copy (D-406) starts with no seats. The game's own copies don't hold this file; Fly's daily copies do. If the file is damaged, players are signed out, the owner is not, and the server says so and never writes over it.
- **Signing out** clears only that device. A new key signs out all of them.

**Not here yet:** the screens to invite and seat players, which come with the new screens, and a player making their own hero. Another player throwing for someone who left is #1297; until then the owner can act for them.

**Why:** Playing as a group needs the server to tell players apart, and a check in the screens alone could be passed by. Accounts with e-mail would need a mail service and hold personal details, for a table of friends. This rules out open sign-up. A key in a link is as good as a password to whoever holds the link, so it should be sent privately.

**Status:** accepted
