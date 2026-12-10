# Put the Student Planner online (PythonAnywhere, free)

This takes about 10 minutes. You end up with your own private planner at
`https://YOURNAME.pythonanywhere.com`. You (and anyone you invite) sign up
inside the app, and every account's data is kept separate.

Replace **YOURNAME** below with your PythonAnywhere username.

## 1. Create the free account

1. Go to <https://www.pythonanywhere.com> and click **Pricing & signup**, then
   **Create a Beginner account** (free, no credit card).
2. Your username becomes your web address, so pick it with that in mind.
3. Confirm your email address.

## 2. Upload the app

1. Open the **Files** tab. You are in `/home/YOURNAME/`.
2. Click **Upload a file** and choose `StudentPlanner-v3.zip`.
3. Open the **Consoles** tab and start a **Bash** console. Run:

   ```bash
   unzip -o StudentPlanner-v3.zip
   cd StudentPlanner && python3 -m pytest -q      # optional: should say "passed"
   ```

## 3. Create the web app

1. Open the **Web** tab and click **Add a new web app**, then **Next**.
2. Choose **Manual configuration** (not Flask or Django), pick the newest
   **Python 3.x**, and click **Next**.
3. Still on the Web tab, find **Code > WSGI configuration file** and click
   the link (`/var/www/YOURNAME_pythonanywhere_com_wsgi.py`). Delete
   everything in it and paste:

   ```python
   import os
   import sys

   sys.path.insert(0, "/home/YOURNAME/StudentPlanner")
   os.environ["PLANNER_HOSTS"] = "YOURNAME.pythonanywhere.com"

   from wsgi import application
   ```

   Click **Save**.
4. Back on the Web tab, under **Security**, switch **Force HTTPS** on.
5. Click the green **Reload** button at the top.

## 4. Use it

Open `https://YOURNAME.pythonanywhere.com`, click **Create an account**,
and you're in. Tick *Start with example data* to get the example routines,
classes and shifts, or leave it off to start empty.

On your phone, open the same address and choose **Add to Home Screen**
(Safari: Share button; Chrome: menu). It then opens like an app.

## Keep it running

* **Every month:** free web apps are switched off after a month unless you
  log in to PythonAnywhere, open the **Web** tab and click
  **Run until 1 month from today**. PythonAnywhere emails you a reminder
  before that. Your data is kept either way.
* **Backup:** in the app, *Habits & routines > Download my data*. All
  accounts live in `/home/YOURNAME/StudentPlanner/data/`; you can download
  that folder from the Files tab.
* **Update to a new version:** upload the new zip, run
  `unzip -o StudentPlanner-v3.zip` in a Bash console, then click **Reload**
  on the Web tab. The `data/` folder is not in the zip, so accounts and
  data stay.

## If something goes wrong

* **"Something went wrong" page or error 500:** Web tab > **Log files** >
  *Error log*; the last lines say what failed (usually a typo in the WSGI
  file, e.g. YOURNAME not replaced).
* **"forbidden":** `PLANNER_HOSTS` must be exactly your address without
  `https://`, e.g. `taha.pythonanywhere.com`.
* **Forgot a password:** there is no email reset (no email server on the
  free plan). In a Bash console you can delete that user's sessions and set
  a new password with:

  ```bash
  cd ~/StudentPlanner && python3 -c "
  from habit_tracker.accounts import Accounts, hash_password; import os, sqlite3
  a = Accounts('data'); salt = os.urandom(16)
  c = sqlite3.connect(a.path); c.execute('UPDATE user SET salt=?, pw_hash=? WHERE username=?', (salt, hash_password('NEW-PASSWORD', salt), 'USERNAME')); c.commit()"
  ```

## How it is protected

* Passwords are stored only as salted PBKDF2-SHA256 hashes; sessions are
  random tokens stored as hashes and expire after 30 days.
* Each account has its own database file, so one user's data can never show
  up in another's.
* Cookies are HttpOnly, SameSite=Lax and Secure; other websites cannot send
  requests on your behalf; repeated wrong passwords are slowed down.
