# Estimation

Estimates are for sequencing and spotting risk, not promises. A good estimate states its assumptions, so anyone can see when it stops being true.

## Use the team's scale

If the team uses story points or a sizing convention, use theirs. Otherwise use T-shirt sizes:

| Size | Roughly | Typical shape |
|---|---|---|
| **XS** | under half a day | Config change, copy fix, one small test |
| **S** | half a day to a day | One endpoint or component change with tests and docs |
| **M** | 2 to 3 days | A vertical slice across two layers, or a migration plus code |
| **L** | about a week | Several components; split it before starting |
| **XL** | more than a week | Too big to estimate: split it or plan a spike first |

Sizes include **tests to 100% coverage, docs, config, migrations, evals and review**. Leaving those out is the most common reason Sandhata estimates slip.

## How to estimate a task
1. Find a similar finished task in the repo or issue history and start from its actual size.
2. Add for the risky parts: auth, tenancy, secrets, money, migrations, concurrency, third-party APIs, prompts or models. Each one usually moves a task up a size.
3. Write the **assumptions** next to the size: "S, assuming the existing booking service can be reused and no schema change is needed."
4. Write the **confidence**: high (done this before), medium, low (new territory). Low confidence on an M or bigger means plan a spike first.

## Rules
- **Never size what you don't understand.** Ask, or plan a spike.
- **Don't estimate in hours for others.** Size the work; the team turns sizes into dates using its own velocity.
- **AI-assisted work is still sized as work.** Agents speed up typing, not review, testing, integration or deployment. Don't halve estimates because an agent will write the code.
- **Re-estimate when an assumption breaks.** Update the issue and say what changed.
- **Sum with a range, not a point.** A plan of eight M tasks is "3 to 5 weeks for one engineer", not "16 days".
