# Mini Group Project 2: Secure-by-Design & Adversarial Session Analysis – Part 1 (blue team)

## Group Members:
- April Harmon
- Ben Hilquist
- Eli Povolny

## Project:

To-Do list app

## Quality Attribute Sccenarios:

| QAS Component | Description |
| --- | --- |
|Source|External Attacker|
|Stimulus|Submits an HTTP request with any session token other than a currently issued, valid token|
|Environment|Normal System Operation|
|Artifact|Server-side session store / lookup table|
|Reponse|Rejects the invalid, expired, or terminated session token and redirects the request to the login endpoint|
|Response Measure|0% of requests with invalid tokens are accepted, and 100% of such requests are logged within 2 seconds|

| QAS Component | Description |
| --- | --- |
|Source|Unauthenticated User|
|Stimulus|Specially crafted login form input such as SQL commands to acces unauthorized information|
|Environment|Normal system operation|
|Artifact|Server-side authentication module|
|Reponse|Inputs are sanitized before identity is validated against user database|
|Response Measure|0% of login manipulation attempts are successful, and the only information returned to the user in an unsuccessful login attempt is that the attempt was unsuccessful|

## Security Requirements