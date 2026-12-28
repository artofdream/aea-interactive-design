# aea-interactive-design: one-page overview

> **One-pager** (28 December 2026; status as of `main` `9fa2dfe`). A one-page overview of `aea-interactive-design`: the mission, why it exists, the problem it solves, how it works, what works and what is still missing, and its current specifications. Status words follow the README's honesty rule: a status word needs a probe in the same session, otherwise it stays Unknown.

> **Mission.** Ship an honest Café Fausse restaurant website that matches the official course requirements, and keep a thin knowledge map that says what is live, what is local and what is future.

**We build a course restaurant website plus its knowledge map, not a production restaurant platform.** The repository holds the Quantic MSAIE **Café Fausse** project and a transfer of the AEA outer harness onto GitHub (issues, pull requests, Actions, knowledge site). The MVP is the official SRS: FR-1 to FR-18 and NFR-1 to NFR-9 (README).

## 1. Why

**Why it matters:** a restaurant website is the digital front door where guests learn about the restaurant, read the menu and book a table, so it has to be clear, correct and reliable.

The SRS describes the Café Fausse web application as the digital front door for a fine-dining establishment, combining a React front end with a Flask back end for table reservations and newsletter signup, and a PostgreSQL database for reservations and customer information (`docs/srs.md`, section 2.1). The knowledge site adds the second goal: a companion layer in plain English and diagrams that cites the official requirement IDs ([knowledge home](../knowledge/index.md)).

## 2. The problem we're solving

**Why it matters:** guests need to find information and book without errors, and the team needs proof that the site does what the assignment asks.

- **Inform guests.** Show the restaurant's name, contact details, hours, menu, history, founders, gallery, awards and reviews (FR-1 to FR-5, FR-10 to FR-14).
- **Book tables correctly.** Take a reservation, check the time slot, assign a random table from 30, and show success or a fully booked error (FR-6 to FR-9, FR-17, FR-18). Never double-book or overbook (NFR-5).
- **Collect newsletter signups.** Validate the email and store it (FR-15, FR-16).
- **Fail honestly.** If the database is missing or unreachable, reservations and newsletter signup return an error and do not pretend the write succeeded (README).
- **Follow the stack constraint.** React with JSX, CSS Flexbox or Grid, Flask REST API, PostgreSQL (SRS section 2.4).

## 3. How

**Why it matters:** one Flask service serving both the React pages and the API keeps the design small, and the same design runs locally and on the staging host.

### Architecture

```mermaid
flowchart TB
  B(["Guest browser"]) --> C["Caddy on staging<br/>TLS, HTTP to HTTPS redirect"]
  C --> F
  subgraph F["Flask backend (backend/cafe_fausse)"]
    SPA["Built React SPA<br/>Home, Menu, Reservations, About, Gallery, Operator"]
    API["REST API /api/*<br/>menu, site, slots, availability,<br/>reservations, newsletter, health"]
  end
  API --> DB[("PostgreSQL<br/>Customers, Reservations")]
  API -. "optional, Future #135" .-> SES["Amazon SES<br/>newsletter confirmation"]
  K["Knowledge site (knowledge/)<br/>GitHub Pages"] -.-> B
```

*Figure 1. Architecture. On staging, the browser reaches Caddy, which forwards to Flask; Flask serves the built React app and the API on the same origin and stores data in PostgreSQL on the same instance ([ADR-0002](adr/0002-staging-topology.md)). Locally, Flask serves the same app directly. The knowledge site is a separate GitHub Pages host.*

### How a reservation is booked

```mermaid
flowchart LR
  G(["Guest fills the<br/>reservation form"]) --> V{"Slot valid<br/>and available?"}
  V -- no --> E(["Error message"])
  V -- yes --> D{"PostgreSQL<br/>reachable?"}
  D -- no --> X(["Error: fail closed"])
  D -- yes --> T{"Fewer than 30<br/>tables booked?"}
  T -- no --> E
  T -- yes --> R["Assign a random<br/>free table"]
  R --> S["Store customer<br/>and reservation"]
  S --> OK(["Success message"])
```

*Figure 2. Reservation flow (FR-6 to FR-9, FR-17, FR-18, NFR-5, NFR-6). A slot with 30 tables already booked returns an error, not a 31st table (README).*

## 4. Functionalities and gaps

**Why it matters:** the coverage map records that the nine visitor journeys passed in local and host checks, while hosting is still temporary staging. Status is as of `main` `9fa2dfe`, 28 December 2026; live host status was not re-probed for this page.

| What works | Status |
|---|---|
| Home, Menu, Reservations, About Us and Gallery pages (FR-1 to FR-14) | **Works** (journeys J1 to J4 PASS, coverage map) |
| Reservation form, availability check, random table from 30, success or fully booked error (FR-6 to FR-9) | **Works** (J5 and J6 PASS) |
| PostgreSQL tables for customers and reservations, Flask booking logic (FR-17, FR-18) | **Works** |
| Newsletter signup with email validation, stored in PostgreSQL (FR-15, FR-16) | **Works** (J7 PASS) |
| Fail closed when PostgreSQL is missing or unreachable | **Works** (J8 PASS, HTTP 503) |
| Responsive layout (NFR-8) | **Works** (J9 PASS, Vite-only local check) |
| Read-only operator snapshot page for the recording demo (not a new SRS requirement) | **Works** |
| Knowledge site on GitHub Pages | **Works** (README probe 2026-09-05: HTTPS GET 200) |
| Weekend staging host for the restaurant | **Partial** (README probe 2026-09-05: HTTPS GET 200; not production forever) |

| Gaps and future work | Status |
|---|---|
| Permanent restaurant hosting ([#22](https://github.com/artofdream/aea-interactive-design/issues/22)) | **Missing** (Future) |
| Newsletter confirmation email through Amazon SES ([#135](https://github.com/artofdream/aea-interactive-design/issues/135)); store-only when unset | **Partial** (optional; delivery Unknown) |
| Reservation lifecycle, cancel / checkout / admin release, menu CRUD, and related extras ([#34](https://github.com/artofdream/aea-interactive-design/issues/34) to [#38](https://github.com/artofdream/aea-interactive-design/issues/38)) | **Missing** (Future, outside the grade floor) |
| Rebuild of the staging host from the repo: no compose file, Caddyfile, Dockerfile or deploy script is committed (ADR-0002) | **Missing** |

## 5. Specifications

**Why it matters:** the specifications fix the required technology and the data rules, so the implementation can be checked against the assignment.

| Specification | Current state |
|---|---|
| Front end | React with JSX (Vite); CSS Flexbox/Grid |
| Back end | Flask REST API, Python 3.12 recommended |
| Database | PostgreSQL; `backend/schema.sql` applied by `python -m cafe_fausse.init_db` |
| Pages | `/`, `/menu`, `/reservations`, `/about`, `/gallery`, plus `/operator` and `/unsubscribe` |
| API | `GET /api/health`, `/api/menu`, `/api/site`, `/api/slots`, `/api/availability`, `/api/operator`; `POST /api/reservations`, `POST /api/newsletter`; `/api/newsletter/unsubscribe` |
| Capacity | 30 tables per time slot (FR-8) |
| Images | Four official course images, plus an allowlisted subset for menu presentation |
| Staging | One AWS Lightsail instance, us-east-1: Caddy, then Flask, then PostgreSQL on the same instance (ADR-0002) |
| Checks | GitHub Actions: SRS freeze present, GitHub-only files, Archify honesty guard, one issue per PR, ADR requirement IDs, API tests against PostgreSQL, frontend build; knowledge site build |

### Key numbers

| Measure | Value | Source |
|---|---|---|
| Functional requirements | FR-1 to FR-18 | `docs/srs.md` |
| Non-functional requirements | NFR-1 to NFR-9 | `docs/srs.md` |
| Tables per time slot | 30 | FR-8 |
| Page load target | Within 3 seconds on standard broadband | NFR-1 |
| Form submission target | Within 2 seconds | NFR-2 |
