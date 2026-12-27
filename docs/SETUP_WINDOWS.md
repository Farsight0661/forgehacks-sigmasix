# Setting up on Windows

You only do this once.

## 1. Install the tools

1. **Python 3.12** from https://www.python.org/downloads/windows/
   (pick "Windows installer (64-bit)"). On the first screen, **tick "Add
   python.exe to PATH"**, then Install.
2. **Git** from https://git-scm.com/download/win (defaults are fine).
3. **VS Code** (optional but handy) from https://code.visualstudio.com, plus
   its "Python" extension.

Check it worked: open **PowerShell** (Start menu, type "PowerShell") and run:

```powershell
python --version     # should say Python 3.12.x
git --version
```

## 2. Get the code

```powershell
cd $HOME\Documents
git clone https://github.com/farsight0661/forgehacks-sigmasix.git
cd forgehacks-sigmasix
```

## 3. Make a virtual environment and install packages

A virtual environment (`.venv`) is a private folder of Python packages just
for this project, so it can't clash with anything else on your computer.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

After `activate`, your prompt starts with `(.venv)`. **Run `activate` again
every time you open a new PowerShell window.**

If PowerShell says *"running scripts is disabled on this system"*, run this
once, then try `activate` again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## 4. Run it

```powershell
python scripts\serve.py
```

Wait for "Ready" (about a minute the first time), then open
http://localhost:8000 in your browser. Press Ctrl+C in PowerShell to stop it.

To get files you can fly in the simulator, run `python scripts\plan_search.py`.
They land in `data\processed\demo\`; double-click the `.png` files there to
look at the plans.

## Common problems

| Message | Fix |
|---|---|
| `'python' is not recognized` | Reinstall Python and tick "Add python.exe to PATH", or use `py` instead of `python` |
| `No module named 'rasterio'` (or similar) | You forgot `.venv\Scripts\activate`, or `pip install -r requirements.txt` didn't finish |
| `Could not download OpenStreetMap data` | The free OpenStreetMap servers are overloaded. Wait a few minutes and run again. If it keeps failing, the error message lists steps to get the same file by hand from overpass-turbo.eu. `prepare_area.py` carries on without trails and roads in the meantime |
| `SSL certificate problem` | Run `pip install --upgrade certifi` and try again. On a school or work network, try a home network |
| `Could not open USGS tile` | Check your internet. USGS data only covers the United States |

## The simulator (PX4 + Gazebo)

The flight simulator runs on Linux, so on Windows it goes inside **WSL2** (a
Linux system built into Windows). See [sim/README.md](../sim/README.md). You
don't need it to work on the data, heat map or planner.
