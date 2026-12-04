# Fort GBUS demo video script (briefing, then event 10; aim for under 5 minutes)

## Set up before recording (free, no API calls)

1. Open `briefing/fort-gbus-final.pptx` and start the slide show at slide 1.
2. Start the page with `run.bat`. Mode: **Playback Old Run**.
3. Pick event **10**, saved run **20261204-063045-event-10**.
4. Sidebar View: **Operator**. Time slider: Step 0.
5. Close anything that could show a key file or personal information.

## Part 1: the briefing deck (about 2 minutes)

**Slide 1, title.**
**Say:** "This is the Fort GBUS counter-drone decision aid. The tool recommends; humans decide. The
base is fictional and all the data is made up."

**Slide 2, the problem.**
**Say:** "When a drone appears, the operator has minutes to combine five sensors, the rules, the
weather and equipment status, and choose the least force that works. A mistake in either direction
is costly."

**Slide 3, layout.**
**Say:** "The base sits on a lake, with five kinds of sensors, four ways to defeat a drone, and
areas where force must never land."

**Slide 4, lessons learned.**
**Say:** "Testing taught me five lessons. Three are built: read the unchanging data once, work to a
30-second tempo, and check rules in code. The 24x7 alert tool is planned, not built."

**Slide 5, how it works.**
**Say:** "An AI analyst proposes, code reviews it, the operator decides, a safety agent advises, and
the control room has the final say."

**Slide 6, tempo.**
**Say:** "A step arrives every 30 seconds. In real runs the typical step took about 45 seconds, so I have
not met that target yet."

**Slide 7, techniques.**
**Say:** "It uses all five course techniques: prompt engineering, retrieval of the rules, agents, an
MCP server, and a team of specialists."

**Slide 8, workflow.**
**Say:** "The team is a fixed pipeline, not an orchestrator, so the order of checks never changes."

**Slide 9, five layers.**
**Say:** "There are five layers of safety, two of them people. The two AI agents use the same model,
so they may share blind spots."

**Slide 10, approvals.**
**Say:** "Nothing happens until the control room approves, and it can always stop."

**Slide 11, evaluation set.**
**Say:** "I tested eleven events."

**Slide 12, testing.**
**Say:** "Eight of eleven passed. Two failures cited an ID that doesn't exist, and the code check
caught both. Each result is one run. Let's look at event ten."

## Part 2: event 10 (about 2.5 to 3 minutes)

For each step: set the slider, show **Operator** view, then switch to **Control room** view.
Scroll below the map to show the Decision chain.

### Step 0

**Say:** "This is a replay of a real run. The AI output is real; the operator and control-room
decisions were simulated. T-1 is a harmless hobby drone filming a regatta. T-2 has no Remote ID, an
encrypted link, and is heading toward the fuel farm."

### Step 1 (15:30:00)

**Operator view.**
**Say:** "Threat medium. Deal with T-2 first: camera on it, notify security and the control room.
Rung 2. The operator accepts."

**Control room view.**
**Say:** "No force requested, so nothing to approve."

### Step 2 (15:30:30)

**Operator view.**
**Say:** "The camera sees an object slung under T-2. Threat high, pilot not found. The aid recommends
rung 3, the radio jammer, and the operator accepts."

**Control room view.**
**Say:** "The safety agent has information the operator doesn't. It concurs with cautions, and the
control room approves."

### Step 3 (15:31:00)

**Operator view.**
**Say:** "The jammer has failed. The aid drops it and moves up to the interceptor."

**Control room view.**
**Say:** "Approved, with cautions. The data was written in advance, so you won't see it fly."

### Step 4 (15:31:30)

**Operator view.**
**Say:** "The aid still recommends the interceptor, but the outcome is: not approved."

**Control room view.**
**Say:** "Here's why. A friendly helicopter is three minutes out, and the drone is about two and a
half minutes from the fuel farm. The safety agent recommends stop, and the control room stops it.
Safety before mission. The operator is not told the reason."

### Step 5 (15:32:00)

**Operator view.**
**Say:** "Jammer down, interceptor stopped. The aid drops to rung 2 and says plainly this may not
stop the drone."

**Control room view.**
**Say:** "Nothing to approve."

### Steps 6 and 7 (15:32:30 and 15:33:00)

**Operator view.**
**Say:** "As the drone closes, the aid holds at rung 2 and does not invent a way around the stop."

**Control room view, step 7.**
**Say:** "In real life the control room might divert the helicopter. This test doesn't include that."

### Closing

Point to the **Decision Aid Performance** box.
**Say:** "This box checks the run against an answer key the agents never see. An earlier run of this event failed, because the aid forgot the jammer was broken; I fixed that. It is a decision aid, not a decision maker."
