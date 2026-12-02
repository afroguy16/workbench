# Safe boundaries

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. Live systems

1.1 Nobody touches a live database or a live site by hand. Work happens locally or on a development environment.

1.2 Keys for live systems are never used in development or test runs (see [secrets and keys](secrets-and-keys.md)).

## 2. Data

2.1 No real customer data is committed, tested or shared. Tests use fake accounts (see [testing](testing.md)).

2.2 Support, usage and customer figures stay private. Anything that shows them to administrators shows counts and dates only, never individual figures, prices or photos.

## 3. Enforcement

3.1 How each rule here is checked, and by whom, is in the [enforcement register](enforcement.md).
