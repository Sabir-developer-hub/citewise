# Engineering onboarding

## First week
1. Get laptop, accounts and hardware security key from IT on day one.
2. Pair with your onboarding buddy every day for the first week.
3. Ship a small change to production by Friday: fixing a typo in the docs counts.

## Development setup
The main repository is a monorepo. Install the toolchain with `make setup`, which installs
Python 3.12, Node 22 and the pre-commit hooks. Run the full test suite with `make test`;
a run takes about 12 minutes, so use `make test-fast` while developing.

## Code review
Every change needs one approving review. Changes to billing, authentication or data deletion
need two reviews, one of them from the owning team. Reviews should be answered within one
working day.

## Deployments
Production deploys run automatically when a change is merged to main, between 08:00 and 16:00
UTC on weekdays. Outside that window a deploy needs approval from the on-call engineer.
Database migrations are deployed separately from application code.

## On-call
Engineers join the on-call rotation after three months. A shift is one week; on-call engineers
get a USD 300 allowance per week and must acknowledge pages within 15 minutes.
