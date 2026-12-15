# Diagrams

Use **Mermaid** in markdown. It renders on GitHub (files, issues, PRs, wikis) and in Azure DevOps wikis, diffs as text and lives next to the code. Use an image only for something Mermaid can't draw, and then keep its source file in the repo too.

**Write Mermaid that renders in both places.** Azure DevOps documents Mermaid for wikis only, supports `graph` but not `flowchart`, and doesn't list C4 syntax. So:
- Use `graph LR` / `graph TD`, `sequenceDiagram`, `erDiagram` and `stateDiagram-v2`. Model C4 levels with `graph` and subgraphs rather than Mermaid's C4 syntax.
- Use simple node IDs, quoted labels, plain `-->` arrows, and no `title`, `style`, `classDef`, HTML or links to subgraphs.
- Keep file paths and URLs out of labels.
- Give each diagram a one-line caption and a short text equivalent, and preview it where it will be read (Azure Repos files and PRs may not render Mermaid at all).

## Which diagram, when

Follow the C4 idea of zoom levels. Draw only the levels that help.

| Question | Diagram | Mermaid type |
|---|---|---|
| What is the system, who uses it, what does it talk to? | System context | `graph` |
| What are the deployable parts and how do they communicate? | Containers | `graph` with subgraphs |
| What happens, in order, for one request or job? | Sequence | `sequenceDiagram` |
| What states can this thing be in? | State | `stateDiagram-v2` |
| What does the data look like? | Data model | `erDiagram` |
| Where does it run, and where are the trust boundaries? | Deployment and data flow | `graph` with subgraphs per network, region or trust zone |

A sequence diagram for the main flow and one for the main failure path usually explain more than any other picture.

## Example: containers with trust boundaries

```mermaid
graph LR
  caller["Caller"] -->|"HTTPS"| api
  subgraph uk["Sandhata cloud, UK region"]
    api["API service"] -->|"SQL, RLS by tenant"| db[("Postgres")]
    api -->|"queue"| worker["Worker"]
  end
  worker -->|"HTTPS, no personal data"| llm["Model provider (external)"]
```

*Containers and trust boundary: callers reach only the API; tenant isolation is enforced in Postgres; only non-personal data leaves the UK region, to the model provider.*

## Rules
- Label every arrow with what flows and how (protocol, sync or async).
- Show **trust boundaries** and regions. They are where security and data-residency questions live.
- Mark external systems and third parties clearly.
- Keep each diagram under about 15 boxes. If it's bigger, split it by level.
- Diagrams must agree with the text. If they disagree, the design isn't finished.
- Don't put secrets, real hostnames, IPs or customer names in diagrams.
