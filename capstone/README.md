# Fort GBUS Counter-Drone Decision Aid

*GBUS 562 capstone. Everything here is made up or public: Fort GBUS is a fictional base, and the
sensors, rules, and events are invented for this project. The weather comes from a public National
Weather Service forecast.*

## What It Does

When an unknown drone appears near a military base, the counter-drone operator has only minutes to
combine sensor readings that often disagree, decide what the drone is and how dangerous it is, and
check the rules of engagement, today's notices, the weather, equipment health, and what lies behind
the target. Only then can they choose the least force that works safely, or no force at all. That is
too much for one person under time pressure, and mistakes go both ways: missing a real threat, or
using force when it is unsafe, unlawful, or unnecessary.

This tool is a decision aid for that operator and for the control room, where the person in charge
of the watch has final authority. For each drone event it runs a fixed pipeline. An
**analyst** (a Claude agent) reads the sensors, weather, equipment health, notices, and site map through MCP tools,
searches the base's rules (RAG), rates the threat, and recommends a response from a seven-rung
escalation ladder (from "monitor" up to the gun), listing the options that are blocked and why. A **reviewer** written in code checks that
recommendation against the rules and data and can turn it into DO NOT ENGAGE. The **operator** accepts, rejects, or
overrides it (an override needs a written reason). Any request for force (the RF jammer or
above) and any override then goes to the **control room**, advised by a **safety agent**, and only
a person there can approve it or stop it.

Steps are 30 seconds apart. The analyst uses its tools at the first step and then receives only
what is new. The page starts each replay at Step 0, a fixed "monitoring" screen: the 24x7 Alert
tool it stands for is planned, not built. The final briefing is
[`briefing/fort-gbus-final-final.pptx`](briefing/fort-gbus-final-final.pptx).

**The tool recommends; people decide.** It never fires, controls, or points anything.

## Demo

**Demo video:** [Watch the 5-minute walkthrough on YouTube](https://youtu.be/cnt6Jc8Z1gw)

The site map below is drawn by the tool from a made-up grid, not from real map imagery. It shows
the sensors, the defeat options, the gun's danger zone over the lake, the U.S.–Canada border, and
the "backstop" areas (what lies behind a target) where force is preferred, conditional, or never
allowed.

![Fort GBUS site map: sensors, defeat options, gun danger zone, and backstop areas](maps/fort-gbus-map.png)

## How to Run

You need Windows with [Python 3.13](https://www.python.org/downloads/) installed.

1. [**Download the project (ZIP)**](https://github.com/michaelsmithpe-ops/GBUS-652-Coursework/archive/refs/heads/main.zip)
   and unzip it (right-click, **Extract All**).
2. In the unzipped folder, open `capstone` and double-click [`run.bat`](run.bat). If Windows warns
   about a downloaded file, choose **More info**, then **Run anyway**.
3. The first start takes a few minutes. The web page then opens in your browser.

`run.bat` installs the packages, builds the rules database, and opens the web page. From the page you
can replay past runs or start a new one with the **Mode** box at the top right. Dry runs are
free. Real runs call Claude and cost money: choose **Live Run (Needs API Key)** and paste an
Anthropic API key for each run (the page never saves it). Runs started from the command line
read the key from `API-Key.txt` in the folder above the repository.
