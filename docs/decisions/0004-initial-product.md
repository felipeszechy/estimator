# 0004. Decisions taken while building the initial product

Status: proposed, for review with the initial product. Each can be changed.

| # | Decision | Why | Alternative |
|---|---|---|---|
| 1 | One SQLite file per project (`.estimator`), holding the working copy, versions and the audit trail | One file to copy, share and back up; transactions make every change atomic | A folder per project; a central database |
| 2 | The audit trail and issued versions are protected by database triggers | Nobody, including the application, can rewrite history | Application checks only |
| 3 | A `.lock` file beside the project names who has it open; others open read-only. Stale after 12 hours | Works on any shared folder (OneDrive, SharePoint sync, network drive) | Check-out through a server |
| 4 | Versions are full compressed snapshots with a SHA-256 fingerprint, plus their results and checks | Comparison and audit never need to recalculate an old version | Storing differences only |
| 5 | A version can be issued only if every blocking check passed when it was saved, and only from In Review | Nothing unchecked reaches a client | Allow issue with a recorded exception |
| 6 | Restoring a version first saves the current work as a version | Restoring can never lose work | Ask the user |
| 7 | Inputs left blank are blank; any rule that needs one shows an error and the checks block issue | A missing number never silently becomes zero | Defaulting blanks to zero |
| 8 | Changing a calendar shares scheduled quantities onto the new periods by overlapping days; quantities outside the new calendar keep their period and fail check K04 | Total volume never changes silently | Asking the user to re-enter quantities |
| 9 | A month, quarter or year segment may start mid-month with a part period | Weekly then monthly calendars are common at project start | Refusing such calendars |
| 10 | Staff, indirect and establishment items keep their period numbers when the calendar changes | Period numbers are what the estimator entered | Shifting them by date |
| 11 | Sensitivity runs on a copy of the model; drivers scale every row of an input by a percentage; Monte Carlo uses triangular distributions and Latin hypercube sampling with a fixed seed | The project never changes; results repeat exactly | Other distributions per driver (can be added) |
| 12 | Schedule of Rates items map costs and quantities by attributes, edited as structured text in the Rate Builder | Each client's schedule differs; mapping by attributes needs no code | A visual mapping editor (planned) |
| 13 | The local API answers only on 127.0.0.1, needs a session token from the window's address, and handles one request at a time | No other program or website can read or change a project; a read never sees half a change | Multiple workers |
| 14 | Estimator stops when its window has been closed for 45 seconds | No hidden process left running | A tray icon |
| 15 | The window is Edge or Chrome in app mode with its own profile | Edge is on every Windows computer; no browser extensions interfere | Electron or WebView2 wrapper |
| 16 | A bare file name is saved in Documents\Estimator | Predictable place for new projects | Asking for a folder each time |
| 17 | Import accepts the field name or its label as a column heading, refuses non-numbers in number columns and reports unknown columns | No silent guessing | Fuzzy matching |
| 18 | The Windows executable is one file built by GitHub Actions on every pull request and on main; it is not yet code-signed | Anyone can download and test each change | Signing (open decision on the certificate) |
| 19 | The Dayworks Factor default stays 1.00 until confirmed | As instructed | — |
| 20 | Interface fonts are bundled (Inter) | Works offline and looks the same on every computer | System fonts |

Open decisions carried forward: cloud service for the shared folder, code-signing certificate, which past projects to migrate, revenue in pre-project periods, language of working documents.
