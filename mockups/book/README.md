# Fantasy book theme mockups

Open any HTML file directly in a browser. Each page links to the same view in
the other variant. In Play, the Settings menu links between the two testing
states. Both variants use the local fonts and shared design tokens in
[`theme.css`](../../src/aigm/web/static/theme.css).

- **A · Single page** puts the scene and cast above one reading column, with italic player actions between paragraphs and a slide-in character sheet. Play and Testing mode keep the action input at the bottom of the window as the story scrolls.
- **B · Open book** puts the story on the left leaf and the scene, cast and sheet on the right, folding into one column on narrow screens.

| Page | A · Single page | B · Open book |
| --- | --- | --- |
| Login | [Login](a/login.html) | [Login](b/login.html) |
| Campaign list | [Campaigns](a/campaigns.html) | [Campaigns](b/campaigns.html) |
| Play, testing off | [Play](a/play.html) | [Play](b/play.html) |
| Play, testing on | [Testing mode](a/play-testing.html) | [Testing mode](b/play-testing.html) |
| Story | [Journal](a/journal.html) | [Journal](b/journal.html) |

The login accepts a sample password to navigate to Campaigns. The action field
is editable and Send turn is disabled. The character sheet shortcuts and tabs
work in both layouts.

The tavern name “The Cold Anvil” and the lines “What is your name?” and “Folk
here call me Smith” come from the Nintendo64 play-test excerpts. The barkeep
name Orsolya comes from a second play-test. The connective narration, speaker
delivery, stats and roll examples are mock data.
[Names play-test](https://github.com/andreaswet/ai-gm/issues/67) ·
[Scene tracking play-test](https://github.com/andreaswet/ai-gm/issues/49)

## Fonts

All files are bundled under the SIL Open Font License 1.1.

| Family | Use | Bundled licence | Fontsource release |
| --- | --- | --- | --- |
| Cormorant Garamond | Display headings | [OFL 1.1](../../src/aigm/web/static/fonts/cormorantgaramond-OFL.txt) | [5.3.0](https://www.npmjs.com/package/@fontsource-variable/cormorant-garamond/v/5.3.0) |
| [Cormorant Garamond Italic](../../src/aigm/web/static/fonts/CormorantGaramond-Italic.woff2) | Variant A player actions | [OFL 1.1](../../src/aigm/web/static/fonts/cormorantgaramond-OFL.txt) | [5.3.0](https://www.npmjs.com/package/@fontsource-variable/cormorant-garamond/v/5.3.0) |
| Source Serif 4 | Prose, controls and italic dialogue cues | [OFL 1.1](../../src/aigm/web/static/fonts/sourceserif4-OFL.txt) | [5.3.1](https://www.npmjs.com/package/@fontsource-variable/source-serif-4/v/5.3.1) |
| Caveat | Variant B player actions | [OFL 1.1](../../src/aigm/web/static/fonts/caveat-OFL.txt) | [5.3.0](https://www.npmjs.com/package/@fontsource-variable/caveat/v/5.3.0) |
