# Door knocking in Slack

One private Slack channel works like an app for knocking foreclosure doors. It shows the day's houses in driving order. Each house has buttons to drive there, open its DataSift record and log what happened. Every result is saved on that house's record.

## What your team does

1. Open the channel. The list posts each weekday at 8:15am. Type `list` for one any time. Each house shows its sale date, who to ask for, the next attempt number, the last knock and what was said, the newest note on its message board and the research headline.
2. Tap **Directions**. Google Maps starts driving you there.
3. Knock. Leave the packet.
4. Tap **No answer, left packet**, or pick another result from **Other result**. Those open a short form: how it went, what they said, when to go back.
5. Next house. Finished houses shrink to one line at the bottom.

You can type instead of tapping. One house on a line:

| Type | What it does |
|---|---|
| `3 no answer left packet` | Logs a knock on house 3 |
| `100 example talked to wife, call Thursday` | Finds the house by its address |
| `status 3 warm lead` | Sets that lead status in DataSift |
| `note 3 owner works nights` | Adds a note. Does not count as a knock |
| `show 3` | That house's history |
| `undo` or `undo 3` | Takes the last one back |
| `skip 4` | Leaves a house off today |
| `add 12 Example St` | Puts a house on the list |
| `list`, `list 8`, `more` | A new list, a shorter one, the next houses |
| `start 9 Example Rd, Knoxville` | Where routes begin |
| `name Sam` | The name that goes on your knocks |

Ask anything else in plain words and Roma answers. She can read the list and each house's history. She cannot log a knock.

**It never guesses a house.** When a message could be two houses, or might not be a house at all, it asks and shows a list to pick from. House numbers are not used twice in a day, so `4` is one house even after a new list is posted.

**A yes counts only where it was asked.** Tap the button, or reply in the question's own thread. An "ok" somewhere else never stops an owner. A question nobody answers in 30 minutes says what was not saved. A stop nobody said yes to is said out in the channel.

## What is saved on the record

| Field | What it holds |
|---|---|
| Door Knock Attempts | 1, 2, 3. Change it in DataSift and the next knock counts from there |
| Door Knock Status | The last result |
| Last Door Knock | The date |
| Next Door Knock | When it comes back. No answer: 2 days, or 1 day in the last week before the sale |

Plus one note on the message board, in the person's own words:

> Door knock attempt 2, Thu Dec 3 2:14 PM, Sam: No answer, left packet. Note: dog in the yard.

Four results change more than that, two minutes later, so an Undo is clean:

| Result | What else changes |
|---|---|
| Interested | Status New Lead, and a post in the sales channel |
| Not interested | Status Not Interested |
| Told us to stop | Do Not Market and the DNC list on every house that owner has. It asks first. Smarter Contact then blocks that person for good |
| Owner died | Verify Deceased. All contact waits for research. Nobody is marked dead |

A record that is already a lead or in a deal keeps its status. The knock still saves, and Slack says so. Sales hears about an interested owner even while DataSift is down.

## Which houses

The `door_knocks` stage in `team/autopilot.yaml` decides. A house is on the list when all of these are true:

- It is tagged Auction Soon and on the Foreclosure list. The `ftm_auction` stage keeps that tag.
- Its foreclosure sale is 1 to 45 days away. A tax sale's date is never used.
- A person owns it, it is worth $700,000 or less, and it has 20% equity or the equity is not known.
- The safety gate would let a person visit: not a lead, not listed, not sold, not Do Not Market.
- Nothing says the owner died.
- It is due. A house just knocked waits for its Next Door Knock date.

## When the owner died

The team does not knock a house whose owner died, or may have. There is one exception: **the house is empty, and research verified a decision maker who has a house of their own nearby.** Then the stop on the list is the decision maker's house. The card says whose door it is, who to ask for and which house it is about. Directions goes to their door. Open record opens the foreclosure.

| Question | How it is answered |
|---|---|
| Did the owner die? | The owner is marked deceased, a tag or list speaks of a death or a probate, the Decedent Name is the owner's name, or the research note says Deceased. Also when research could not settle it and a source says the owner died. "Unknown" alone does not count: it only means nobody could prove the owner is alive |
| Is it settled? | Not while the record is tagged Verify Deceased or Death Reported, and not when the research only says maybe |
| Is the house empty? | Your team's last knock there said Vacant, or DataSift marks it vacant. If somebody answered there since, it is not empty |
| Who decides, and where do they live? | The first person the research on this box verified as a living signer, at their own address. Never the owner of record, never whoever died, never somebody a newer research note says died |
| Can we go there? | A real street address in the same state, within 40 miles (`home_miles`). Not the empty house, not a PO box or a mailbox store, not a house of theirs that is held for any reason (Do Not Market, a lead, listed and the rest), and not a door where somebody told us to stop |

When any of it is in doubt, nobody is sent, and the list says why.

What is logged there goes on the foreclosure's record. The status reads `Decision maker's house: No answer`, and the note says `At the decision maker's house` and the address. `Owner died` is not on that menu. If someone types the empty house's address instead, it asks whether they mean the decision maker's door. **Told us to stop** there stops that door for good: every other card for it comes off the list, and their own house and any other estate they decide are stopped too.

## Setting it up

1. `python src/agents/cli.py doorknock setup` shows what is there. Add `--commit` to make the four fields.
2. `python src/agents/cli.py doorknock proof --record <a test record> --commit` logs one knock, reads it back, takes it back, and reads that back. It refuses a real lead.
3. In Slack, make a private channel such as `#door-knocking` and type `/invite @` and the app's name.
4. At api.slack.com/apps open the app, then **Interactivity & Shortcuts**, and switch it on. This is what lets a button reach the app. An app made from the current manifest already has it.
5. Run `doorknock setup` again. It prints the channel's id. Set it as `AGENTS_SLACK_DOORKNOCK_CHANNEL` on the box and redeploy.
6. The app says hello in the channel with one test button. Tap it, and the buttons turn on.

`AGENTS_DOORKNOCK_START` sets where routes begin. `users:read` under OAuth & Permissions puts real first names on the knocks. Without it each person is asked once.

## Practice, then live

`mode: "plan"` is practice. The list posts, every button works, and nothing is written to DataSift. Each practice list says so. `mode: "live"` saves. A practice knock is never saved later, and a practice list is refused once the stage is live.

## When something goes wrong

- **DataSift is down.** The knock is kept and tried again after 1, 5 and 15 minutes, then every hour for two days. Attempts stay in the order they happened. If somebody changed the record meanwhile, theirs stands and the knock is counted after it.
- **DataSift says no to one thing** (a status it does not know, a note it will not take). The rest is saved, Slack says what was not, and nothing else for that house waits.
- **Slack drops a post.** The old list stays up until the new one is.
- **The app restarts.** Every tap, form and message was written down before Slack was told it arrived, so it picks up where it stopped. Nothing is lost or counted twice.
- **Two people log one house.** Within ten minutes the second is asked: replace it, or count both? A stop, a lead, a no or a death is never held up by that. When the same person adds one (the packet was left, then the owner came out), it keeps the same attempt number.
- **A wrong house.** Type `undo`. The fields go back, the note comes off, and a status goes back unless somebody changed it since. A tag somebody else added stays.
- **A message you edited.** The first version was already read. Type `undo`, then the new result.

No phone number, email or owner's last name is shown in Slack. A relative's name in a research line is, because that is who to ask for.

`python src/agents/cli.py doorknock preview` prints today's houses without Slack. `doorknock status` lists what is saved, waiting and failed on that machine. The public health page shows counts only.
