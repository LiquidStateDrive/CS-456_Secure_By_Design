# Mini Group Project 2: Secure-by-Design & Adversarial Session Analysis – Part 1 (blue team)

## Group Name:
Pebble Wrestlers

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
1. The server-side session store will remove session token after user has been inactive for 180 seconds
2. The server-side session store will remove session token after user has logged out
3. The server-side autentication module will require a password minimum length of 12 characters
4. The server-side authentication module will parameterize user input for login

## Requirement Implementation
1. In todo.py when a session is created by the function create_session it takes the current time and adds a varible called SESSION_TTL which is the time to live for the session token. Once this SESSION_TTL has expired the user is logged out. 
2. In todo.py when a user sends a logout request coming from the user it removes the session token and sets it to expired tokens as seen in lines 582-585. This makes it so expired tokens can't be used by an unauthorized user to modify the previous user's data.
3. In todo.py when a user is inputing a password when making an account it uses the PASSWORD_MIN_LENGTH varible which is checked against to make sure users are following proper password guidelines.
4. In todo.py user input is parameterized by using the ? which is a parameter placeholder used in prepared statements to safely pass values into a query at runtime. This is seen in any of the login validation like in the function get_user_profile.

## Github Link
https://github.com/LiquidStateDrive/CS-456_Secure_By_Design.git 