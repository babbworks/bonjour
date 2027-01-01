# Joining a Device by Cable: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A plugged-in device is accepted, given a free tag and a person, and both sides remember it.

**Architecture:** `bonjour join` talks a three-line protocol over the serial port and records the result in the register; `send` puts it on the board. The device side is a separate, last task.

**Tech Stack:** Python 3.10+ standard library (`termios` for serial). Arduino C++ for the T-QT Pro.

**Spec:** `docs/superpowers/specs/2026-12-30-bonjour-ids-design.md`, "Joining a station".

## Global Constraints

- Standard library only; no `pyserial`.
- Cable first. No codes to type or compare. No PIN at power-up; the record carries `pin: "off"` until the PIN plan.
- Records are added, never edited. Joining grants no authority.
- Test first. Commit after each task only if the owner has asked for commits.
- **Do not flash, erase or punch the device without the owner's go.** Opening its port restarts it and adds a clock entry.

## Protocol

```
station  J
device   JOIN 1 <device-id> <tag> <count>
station  K <tag> <person-number>
device   JOINED <device-id>
```
Lines end `\n`. Any other line from the device is ignored. `<device-id>` is `d-` and 16 hex digits.

## Review Focus

- The device is still starting when the port opens: `J` is repeated until answered, up to 15 s, then a plain error.
- Unplugged between `K` and `JOINED`: nothing is recorded, and running `join` again finishes it.
- The same device joined twice: one device entry; the later join replaces its person.
- A device whose tag another already holds: it is given a free one; earlier numbers stay.
- A malformed `JOIN` line (boot noise, short line): ignored, never recorded.

---

### Task 1: Serial link

**Files:** Create `src/bonjour/link.py`; test `tests/test_link.py`.

**Interfaces:** Produces `Link(path: str)`, a context manager with `write_line(text: str) -> None` and `read_line(timeout: float) -> str | None`; raises `LinkError`.

- [ ] **Step 1: Failing test**, on a real pseudo-terminal:

```python
def test_lines_cross_a_pty(self):
    main, other = os.openpty()
    with link.Link(os.ttyname(other)) as port:
        os.write(main, b"noise\r\nJOIN 1 d-00aa BX 0\r\n")
        self.assertEqual(port.read_line(1), "noise")
        self.assertEqual(port.read_line(1), "JOIN 1 d-00aa BX 0")
        self.assertIsNone(port.read_line(0.1))
        port.write_line("J")
        self.assertEqual(os.read(main, 10), b"J\n")

def test_missing_port(self):
    with self.assertRaises(link.LinkError):
        link.Link("/dev/does-not-exist").__enter__()
```

- [ ] **Step 2:** Run `python3 -m unittest tests.test_link`; expect import failure.
- [ ] **Step 3:** Implement: raw mode, 115200, `select` for the timeout, a byte buffer for partial lines.
- [ ] **Step 4:** Run again; expect PASS.

### Task 2: The join exchange and its record

**Files:** Create `src/bonjour/join.py`; modify `src/bonjour/register.py`; test `tests/test_join.py`.

**Interfaces:**
- Consumes: `Register.find`, `Register.new`, `ids.new_device`.
- Produces: `join.offer(port, wait: float = 15.0) -> dict` (`device`, `tag`, `count`); `Register.join(offer: dict, person_ref: str, *, now) -> dict` (`device`, `tag`, `person`, `thing`); `Register.joined() -> list[dict]`; `join.accept(port, result: dict, person_number: str) -> None`.
- Record: `{"form": "bonjour-join/1", "device", "tag", "thing", "person", "how": "cable", "pin": "off", "by", "count", "at"}`, event `"join"`. `thing` is the id of a `device` birth the station makes on first join, named with the tag.

- [ ] **Step 1: Failing tests** with a scripted port object (a list of lines in, a list out):

```python
def test_offer_skips_noise_and_bad_lines(self):
    port = Script(["boot...", "JOIN 1 short", "JOIN 1 d-0123456789abcdef BX 0"])
    self.assertEqual(join.offer(port, wait=1)["tag"], "BX")

def test_silent_device_is_an_error(self):
    with self.assertRaises(join.JoinError):
        join.offer(Script([]), wait=0.2)

def test_taken_tag_gets_a_free_one(self):
    mine = self.reg.new("person", "Ann", now=1)
    taken = mine["number"].split("-")[0]
    got = self.reg.join({"device": DEV, "tag": taken, "count": 0},
                        mine["number"], now=2)
    self.assertNotEqual(got["tag"], taken)

def test_joining_twice_keeps_one_device(self):
    a = self.reg.new("person", "Ann", now=1)
    b = self.reg.new("person", "Bo", now=1)
    first = self.reg.join(OFFER, a["number"], now=2)
    second = self.reg.join(OFFER, b["number"], now=3)
    self.assertEqual(second["thing"], first["thing"])
    self.assertEqual([j["person"] for j in self.reg.joined()], [b["id"]])

def test_only_a_person_can_hold_a_device(self):
    shop = self.reg.new("customer", now=1)
    with self.assertRaises(register.RegisterError):
        self.reg.join(OFFER, shop["number"], now=2)
```

- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement. A tag is taken if the station's own device or another joined device holds it.
- [ ] **Step 4:** Run the whole suite; expect PASS.

### Task 3: `bonjour join` and sending it

**Files:** Modify `src/bonjour/cli.py`, `src/bonjour/send.py`, `README.md`; test `tests/test_identity_commands.py`.

**Interfaces:** `bonjour join --port PATH` prints the offer and changes nothing; with `--person REF` it records, sends `K`, waits for `JOINED`, then saves. Sent as `ATTEST` citing the device birth and the person birth, record in `data.kernel.join`, bridge `bridge/bonjour-join/1`.

- [ ] **Step 1: Failing tests:** `test_join_without_person_changes_nothing`; `test_no_joined_reply_records_nothing`; `test_join_arrives_on_the_board` (real Writer: last act `c == 10`, two cites, `data.kernel.join.how == "cable"`).
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement; record only after `JOINED`.
- [ ] **Step 4:** `STREAM_REPO=<stream> python3 -m unittest discover -s tests`; expect PASS.

### Task 4: The T-QT's side (needs the owner's go to flash)

**Files (babb-pi):** Create `device/proto-plain/src/join.c`, `join.h`, `test/test_join.c`; modify `src/main.cpp`, `README.md`.

**Interfaces:** `int join_offer_line(char *out, size_t cap, const char *device, const char *tag, unsigned count)`; `int join_accept_line(const char *line, char tag[3], char person[8])` returns 0 only for a well-formed `K`. Serial `J` and `K`. Id, tag, person kept in `Preferences` namespace `bonjour`, made on first start with `esp_random`.

- [ ] **Step 1:** Host tests for both functions, including a `K` with a long or missing field (refused). Run; expect FAIL.
- [ ] **Step 2:** Implement `join.c`; run host tests; expect PASS. `pio run` builds.
- [ ] **Step 3:** Ask the owner; check the device's state; flash; `bonjour join --port <port>` shows its offer.
