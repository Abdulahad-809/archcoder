# Sample output

`space-fractions` is the project that ArchCoder generated from the two files in `examples/space-fractions`, on 31 December 2026. Nothing that the model wrote was edited by hand. One file belongs to ArchCoder and was updated afterwards: `smoke/layout-audit.js`, because its first version reported a hidden picture as a problem on Windows. `space-fractions-run-log` shows how it was made: the structured design, the run report, and every request, answer and tool call.

| | |
| --- | --- |
| Model | deepseek-v4-pro |
| Time | 31.7 minutes, 140 requests |
| Estimated cost | $0.60 |
| Design elements found | 38 of 38 |
| The project's own tests | 44 of 44 passed |

Start it with `npm install` and `npm start` (Node.js 22 or newer). `npm run package` builds `dist/SpaceFractions-win32-x64/SpaceFractions.exe`.

![Start screen](screenshots/start.png)
![A wrong answer with its explanation](screenshots/feedback.png)
![A harder question](screenshots/harder-question.png)

## Known flaws

These were found by playing the game. They are listed here because the output is shown as it is.

- In circle questions the unshaded part has no dividing lines, so the number of parts is harder to count.
- The ring of the planet in the menu is slightly cut off on the left.
- The administrator can change questions but cannot add or remove them.
