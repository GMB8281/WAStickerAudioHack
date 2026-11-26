# WAStickerAudioHack

**Sound sticker injection into WhatsApp's private database — making the official client send custom stickers with audio, natively.**

> Research conducted in November 2026, immediately after WhatsApp began rolling out
> "sound stickers" (stickers with embedded audio) on Android.

---

## ⚠️ Disclaimer

This repository documents **security research performed on my own device, with my own
accounts**. It is published for educational purposes.

- **Root is required.** Nothing here works on a stock device.
- Modifying WhatsApp's private data **violates its Terms of Service** and may get your
  account **banned**. Use a **secondary account** for any testing.
- This is **not** a remote exploit: no servers are attacked, no encryption is broken,
  no other user's data is touched. See [Ethical scope](#ethical-scope).
- The database schema is a moving target while the feature is still rolling out.
  Everything here was validated against WhatsApp for Android **2.26.x (Nov 2026)**.

---

## Table of Contents

1. [TL;DR — The Vulnerability](#tldr--the-vulnerability)
2. [Background: how sound stickers actually work](#background-how-sound-stickers-actually-work)
3. [The investigation, step by step](#the-investigation-step-by-step)
   - [Phase 1 — Filesystem archaeology](#phase-1--filesystem-archaeology-public-media)
   - [Phase 2 — Root: discovering `stickers.db`](#phase-2--root-discovering-stickersdb)
   - [Phase 3 — Mapping the schema and the join](#phase-3--mapping-the-schema-and-the-join)
   - [Phase 4 — Trying (and failing) to crack the image hash](#phase-4--trying-and-failing-to-crack-the-image-hash)
   - [Phase 5 — The empirical breakthrough](#phase-5--the-empirical-breakthrough-the-hash-is-never-validated)
   - [Phase 6 — Injecting full sticker packs](#phase-6--injecting-full-sticker-packs)
   - [Phase 7 — The one-pack-per-hash constraint and hash rotation](#phase-7--the-one-pack-per-hash-constraint-and-hash-rotation)
4. [Technical reference](#technical-reference)
5. [The scripts](#the-scripts)
6. [Verified results](#verified-results)
7. [Ethical scope](#ethical-scope)
8. [Roadmap: the app](#roadmap-the-app)
9. [Limitations & compatibility](#limitations--compatibility)
10. [Acknowledgments](#acknowledgments)

---

## TL;DR — The Vulnerability

WhatsApp for Android persists sound stickers as **rows in a private SQLite database**
(`stickers.db`) plus **two files on disk** (a `.webp` and an `.opus`). When you send a
sticker from your favorites, recents, or a user-created pack, the official client
**reconstructs the entire outgoing message — including the embedded audio — purely from
those rows and files**, then uploads and sends it through its own official, end-to-end
encrypted pipeline.

The flaw: **the client never validates the content hash stored in the
`hash_of_image_part` column against the actual file**, and it never checks whether a
sticker row originated from a legitimate receive/creation flow. Any row planted in the
database (with root) is treated as a first-class, authentic sticker:

- it renders in the sticker picker **with the sound badge**,
- it is sent **with audio** by the official client,
- recipients receive a **fully valid, native sound sticker**.

Since WhatsApp's public sticker API (the `WhatsApp/stickers` ContentProvider protocol)
has **no audio support whatsoever**, this missing local validation is currently the only
known way for a third party to produce sound stickers that the official client itself
sends — no unofficial protocol library, no companion session, no server-side abuse.

**Proof of concept:** a sticker made from my own art (`brazil.webp`) and my own audio
(`brazil.opus`), injected with an *arbitrary* image hash, was sent with sound by the
unmodified official WhatsApp client. 🎯

---

## Background: how sound stickers actually work

### Two independent media blobs, tied by protobuf

The first surprise: the `.webp` you find in the public
`Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Stickers/` folder is a **completely
ordinary WebP**. The audio does **not** live inside it. Community reverse engineering
(Baileys issue #2932, Nov 24–25 2026) confirmed the wire layout:

```
Message
└── 134: audioStickerMessage          // NEW top-level FutureProof-style wrapper
    └── 1: Message                    // a complete nested Message
        └── 26: stickerMessage
            ├── fields 1..22          // the usual WebP metadata (url, sha256, mediaKey…)
            ├── 24: varint            // new; always 0 in captured samples
            ├── 25: bytes             // optional associated emoji (UTF-8)
            └── 26: audioMessage      // a COMPLETE, independent AudioMessage
                ├── 1: url            // its own CDN download URL
                ├── 2: mimetype       // "audio/ogg; codecs=opus"  (exact string matters)
                ├── 3: fileSha256
                ├── 4: fileLength
                ├── 5: seconds
                ├── 7: mediaKey       // its own encryption key
                ├── 8: fileEncSha256
                ├── 9: directPath
                └── 18: streamingSidecar
```

Key facts:

- WebP and audio are **two separate uploads to the CDN**, each with its own URL,
  SHA-256 and media key, encrypted independently.
- The audio is plain **Ogg/Opus** — the same format as regular WhatsApp audio. If the
  mimetype arrives as just `audio/ogg` (without `codecs=opus`), the sticker renders but
  the sound doesn't play.
- The practical audio limit is **size (~1 MB), not duration** — the editor trims to
  ~10 s, but longer clips play fine if small enough.
- Outdated protocol libraries decode these as "empty messages" because they drop the
  unknown field 134.

### Four mechanisms, not one

Static RE of the APK separates features that are easy to conflate:

| Mechanism | Field | What it is |
|---|---|---|
| `isLottie` | 21 of `StickerMessage` | flag: payload is a `.was` Lottie ZIP |
| `lottieStickerMessage` | 74 of `Message` | FutureProof wrapper for Lottie |
| `audioMessage` | **26 of `StickerMessage`** | **the embedded sound-sticker audio** |
| `audioStickerMessage` | **134 of `Message`** | the new FutureProof wrapper |

The `.was` files I found in the stickers folder (ZIPs containing
`animation/animation.json` + `.trust_token`) are **Lottie vector stickers** — a different,
older feature (mid-2024), signed with ES256 JWTs. They are **not** related to audio, and
their signature protection does **not** apply to the WebP+Opus sound-sticker path.

---

## The investigation, step by step

### Phase 1 — Filesystem archaeology (public media)

Starting point: *"I went into the stickers folder and only saw a normal webp."*

- `xxd` on a received sticker showed it ends with the standard third-party **EXIF pack
  metadata** JSON (`sticker-pack-id`, `sticker-pack-name`, `sticker-pack-publisher`) —
  nothing appended, no audio.
- Adjacent `PTT-…WA00NN.opus` files (same-day sequential counters) looked like candidate
  audio pairs — **red herring**: they were just conversation voice notes.
- The mysterious `.was` files turned out to be Lottie ZIPs (see above) — also unrelated.

**Conclusion:** the public media tree only exports the *visual shell*. The audio of a
sound sticker is downloaded, decrypted and cached in the app's **private storage**,
never exported. Filesystem archaeology without root hits a dead end here.

### Phase 2 — Root: discovering `stickers.db`

With root, a probe script swept recently-modified files under
`/data/data/com.whatsapp/` and dumped every sticker-related database. The jackpot:

```
databases/stickers.db
  Tables: stickers, sticker_audio, starred_stickers, recent_stickers,
          installed_sticker_packs, sticker_pack_order, …
```

**A dedicated `sticker_audio` table exists.** The audio is persisted, indexed, and —
crucially — *joined by hash* to the sticker tables that feed the picker.

### Phase 3 — Mapping the schema and the join

Dumping real rows after receiving/favoriting a sound sticker revealed the full design:

```
stickers.plain_file_hash          ─┐
starred_stickers.plaintext_hash   ─┼──►  sticker_audio.plaintext_hash
recent_stickers.plaintext_hash    ─┘        (same key = hash of the WEBP file)
                                              │
                                              ├─ file_sha256 (raw 32-byte BLOB of the OPUS)
                                              ├─ file_path   (basename of the .opus)
                                              ├─ mimetype    ("audio/ogg; codecs=opus")
                                              ├─ duration_seconds / file_length
                                              └─ waveform    (nullable)
```

The decisive proof that `sticker_audio.plaintext_hash` is the hash of the **WebP** (not
the audio): two rows with **different** `plaintext_hash` values pointed to the **same**
`file_sha256`/`file_path` — two stickers sharing one deduplicated `.opus`. If the key
were the audio hash, the PRIMARY KEY would collide.

Also notable: `starred_stickers` and `recent_stickers` have **no audio column at all**.
The client performs the join with `sticker_audio` **at send time** — which is exactly
what makes injection viable.

Private storage layout discovered:

```
/data/data/com.whatsapp/
├── databases/stickers.db
└── files/
    ├── Stickers/            # <base64(sha256(webp))>.webp   ('/' replaced by '-')
    │   └── <pack-id>.png    # pack tray icons
    ├── StickerAudio/        # cache of ALL received sound-sticker audio
    └── SavedStickerAudio/   # audio of saved/favorited stickers ← sticker_audio points here
```

### Phase 4 — Trying (and failing) to crack the image hash

Two of the three hashes fell immediately, verified byte-for-byte against pulled files:

| Hash | Recipe | Status |
|---|---|---|
| `plain_file_hash` / `plaintext_hash` | `base64(sha256(entire .webp file, EXIF included))` | ✅ confirmed |
| `.opus` filename | `base64(sha256(opus bytes))`, `/` → `-` | ✅ confirmed |
| `hash_of_image_part` | **unknown** | ❌ resisted every attempt |

A key observation: the *pack* copy (111,002 bytes) and the *saved* copy (111,038 bytes)
of the same sticker differ **only in 36 bytes of EXIF**, yet share the **same**
`hash_of_image_part` in the database (`uGcL+Wp2u/hNVZZ8DN/nA2bvY24Ny+O86yBe/7eh5cg=`).
So it is an **EXIF-invariant identity of the visual content**. But *which* transformation?

Two throwaway cracking tools (`crack_sticker_hashes.py`, `crack_image_part.py` — used
during research, not included in this repo) brute-forced every plausible hypothesis:

| Hypothesis for `hash_of_image_part` | Result |
|---|---|
| `sha256(RIFF rebuilt without EXIF)` | ❌ |
| `sha256(RIFF without EXIF + XMP + ICCP)` | ❌ |
| `sha256(chunks without the RIFF header)` | ❌ |
| `sha256(concatenated image chunk payloads, no headers)` | ❌ |
| `sha256(VP8X payload alone)` | ❌ |
| `sha256(file prefix before the metadata chunk)` | ❌ |
| `sha256(original bytes with the EXIF chunk excised)` | ❌ |
| `sha256(decoded RGBA pixels — frame 0 / all frames / 64×64)` | ⚠️ never actually ran (Pillow absent, ffmpeg failed silently) |

Every image-only transformation produced **identical hashes for both copies** (confirming
the concept), but **none matched** the stored value. The exact derivation of
`hash_of_image_part` remains unknown to this day.

### Phase 5 — The empirical breakthrough: the hash is never validated

Instead of continuing to crack the hash analytically, I asked a better question:
**does the client even check it?**

Two-stage empirical test:

- **Stage A** — inject the *real* pulled WebP + Opus with the *real* image hash, adding a
  row to `starred_stickers`. Result: the sticker appeared in **Favorites**, and the
  official client **sent it with audio**. The send path demonstrably reads
  `sticker_audio` and re-attaches the sound.
- **Stage B** — inject **my own art** (`brazil.webp` + `brazil.opus`) with
  `hash_of_image_part` set to an **arbitrary value** (the plaintext hash itself).
  Result: **it worked.** Rendered with the sound badge, sent with audio, received as a
  native sound sticker.

> **`hash_of_image_part` is not validated against the file content.** It appears to be a
> dedup/search key only. This is the core of the vulnerability: WhatsApp trusts its
> local sticker store completely, with no integrity verification and no provenance
> check on database rows.

### Phase 6 — Injecting full sticker packs

The same trust extends to `installed_sticker_packs`. Inserting a pack row
(`installed_pack_type = 'user_created'`, `is_created_by_me = 1`, any unique string as
`installed_id` — a UUID works), planting a tray icon PNG, and registering stickers with
`sticker_pack_id` + `order_in_pack` + their `sticker_audio` rows produces a **complete
custom pack of sound stickers** inside the official picker. No ContentProvider, no
third-party app handshake, no signature.

### Phase 7 — The one-pack-per-hash constraint and hash rotation

One real constraint surfaced: `stickers.plain_file_hash` is the PRIMARY KEY, with a
single `sticker_pack_id` column — so **one file (by content hash) belongs to exactly one
pack**. Re-using the same WebP in a second pack silently *moves* it, emptying the first.

The elegant fix comes straight from the Phase 4 finding: since the visual identity is
EXIF-invariant, **rewriting the EXIF chunk with a random nonce changes the file bytes
(and thus `plain_file_hash`) without changing the image**. Each pack gets its own
"instance" of the same art. Audio dedup still works — many WebP hashes can point to one
`.opus`.

This *hash rotation* is now **implicit and always-on** in
[`scripts/inject_sticker_pack.py`](scripts/inject_sticker_pack.py).

---

## Technical reference

### Abridged schema (as dumped from a real device)

```sql
CREATE TABLE stickers (
  plain_file_hash TEXT NOT NULL,     -- base64(sha256(ENTIRE webp file))
  mime_type TEXT,                    -- 'image/webp'
  height INTEGER, width INTEGER,     -- 512 x 512
  sticker_pack_id TEXT,              -- membership; NULL for loose stickers
  file_path TEXT,                    -- FULL path under files/Stickers/
  file_size INTEGER,
  hash_of_image_part TEXT,           -- visual identity — NEVER VALIDATED
  is_lottie INTEGER,
  order_in_pack INTEGER,
  emojis TEXT,
  PRIMARY KEY(plain_file_hash)
);

CREATE TABLE sticker_audio (
  plaintext_hash TEXT NOT NULL,      -- == the WEBP hash above
  file_sha256 BLOB NOT NULL,         -- RAW 32-byte sha256 of the opus (not base64!)
  file_path TEXT NOT NULL,           -- BASENAME only, resolved against SavedStickerAudio/
  mimetype TEXT NOT NULL,            -- 'audio/ogg; codecs=opus'
  duration_seconds INTEGER NOT NULL,
  file_length INTEGER NOT NULL,
  waveform BLOB,                     -- nullable
  PRIMARY KEY(plaintext_hash)
);

-- starred_stickers / recent_stickers: keyed by plaintext_hash, NO audio column.
-- installed_sticker_packs: installed_id TEXT PK (UUID), name, publisher, tray path,
--                          installed_pack_type='user_created', is_created_by_me=1, …
```

### Filename convention

Standard base64 of the SHA-256, with **`/` replaced by `-`**; `+` and `=` are kept.
Example: hash `lgi74j…/nvHz…=` → file `lgi74j…-nvHz…=.webp`.

### Injection blueprint

1. Generate/normalize a **512×512 WebP** (≤100 KB static / ≤500 KB animated) and an
   **Ogg/Opus** clip.
2. Rewrite the WebP's EXIF chunk with a unique nonce (hash rotation).
3. Compute `H_webp = base64(sha256(webp))` and `H_opus = sha256(opus)` (raw).
4. Plant `files/Stickers/<H_webp, / → ->.webp` and
   `files/SavedStickerAudio/<base64(H_opus), / → ->.opus`, owned by the app's uid:gid.
5. Insert rows into `stickers` + `sticker_audio` (+ `starred_stickers`, or
   `installed_sticker_packs` for packs), all joined by `H_webp`.
6. Restart WhatsApp. The official client does the rest: CDN upload, protobuf assembly
   (embedded `audioMessage`), Signal encryption, delivery.

### Preparing compatible audio

```bash
ffmpeg -i input.mp3 -t 10 -vn -map 0:a:0 -ac 1 \
  -c:a libopus -b:a 32k -application voip output.opus
```

(`-vn -map 0:a:0` matters: community RE found that ffmpeg's default cover-art handling
can embed a Theora stream that breaks playback.)

### Operational gotchas learned the hard way

| Problem | Solution |
|---|---|
| WAL conflicts / stale reads | `am force-stop com.whatsapp` before touching the DB; `PRAGMA wal_checkpoint(TRUNCATE)` |
| DB left root-owned after `sqlite3` | `chown <app uid:gid>` on `stickers.db`, `-wal`, `-shm` afterwards |
| SELinux context of planted files | `cp` (not `mv`) into app dirs — inherits `app_data_file` context |
| `adb push` into root-owned subdirs | Push **directly** to `/data/local/tmp` (shell-writable); SELinux denies `chmod 777` there |
| Inline SQL via `adb shell su -c` | Parentheses break shell quoting — always pipe an `.sql` **file** into `sqlite3` |
| Rollback | Every run backs up the DB (`stickers.db.bak-<ts>`); restore with `--restore` |

---

## The scripts

```
WAStickerAudioHack/
├── README.md
└── scripts/
    ├── inject_sound_sticker.py    # single sound sticker → Favorites
    └── inject_sticker_pack.py     # full sound-sticker packs → picker
```

Both are **self-contained Python 3** (standard library only — no `pip install`), driving
the device over `adb`. They do not depend on each other.

### [`scripts/inject_sound_sticker.py`](scripts/inject_sound_sticker.py)

Injects one WebP+Opus pair into `stickers` + `sticker_audio` + `starred_stickers`, so it
shows up in **Favorites** and can be sent with audio by the official client.

```bash
# Inject your own sound sticker (arbitrary image hash — the whole point)
python3 scripts/inject_sound_sticker.py --webp my.webp --opus my.opus --image-part-hash auto

# Preview the SQL without touching anything
python3 scripts/inject_sound_sticker.py --webp my.webp --opus my.opus --dry-run

# Roll back to the latest automatic backup
python3 scripts/inject_sound_sticker.py --restore
```

| Flag | Meaning |
|---|---|
| `--webp` / `--opus` | Input files |
| `--image-part-hash` | `auto` = reuse the plaintext hash (proves non-validation), or pass an explicit value |
| `--duration` | Fallback duration if `ffprobe` is unavailable |
| `--dry-run` | Print SQL + target paths only |
| `--restore` | Restore the most recent DB backup |

### [`scripts/inject_sticker_pack.py`](scripts/inject_sticker_pack.py)

Creates or extends **complete sticker packs with sound**, registered as
`user_created`. Current version highlights:

- **Hash rotation is implicit and always on** — every WebP gets a fresh EXIF nonce, so
  the same art can live in unlimited packs without collisions.
- **Batch mode** — many stickers in a single invocation.
- Magic-byte validation (`RIFF…WEBP`, `OggS`) before anything is written.
- Automatic DB backup, ownership repair, WAL checkpoint, clean restart.

```bash
# New pack with several sound stickers at once
python3 scripts/inject_sticker_pack.py --name "hacked by GMB8281" --publisher "GMB8281" --emoji 🇧🇷 \
  --sticker a.webp a.opus b.webp b.opus c.webp c.opus

# Append more stickers to an existing pack (order continues from the end)
python3 scripts/inject_sticker_pack.py --pack-id <UUID> --name "hacked by GMB8281" \
  --sticker new1.webp new1.opus new2.webp new2.opus

# Resync a pack: replace its entire content with this set
python3 scripts/inject_sticker_pack.py --pack-id <UUID> --name "hacked by GMB8281" --replace \
  --sticker a.webp a.opus

# Inspect packs and sticker counts
python3 scripts/inject_sticker_pack.py --list
```

| Flag | Meaning |
|---|---|
| `--name` / `--publisher` | Pack identity shown in the picker |
| `--pack-id` | Reuse an existing pack (omit to auto-generate a fresh UUID) |
| `--sticker WEBP OPUS [WEBP OPUS …]` | One or many pairs; flag may also be repeated |
| `--replace` | With `--pack-id`: remove old members and resync |
| `--tray` | Custom tray icon PNG (a solid 64×64 is generated otherwise) |
| `--emoji` | Emoji association for the stickers |
| `--list` / `--dry-run` | Inspection / preview |

### Requirements

| Requirement | Notes |
|---|---|
| PC with `adb`, device authorized | `adb devices` must list it |
| Python 3 on the PC | Standard library only; `ffprobe` optional (audio duration) |
| Root with `su` via adb | Magisk / KernelSU etc. |
| `sqlite3` binary on the device | Present on most ROMs; check `adb shell su -c 'which sqlite3'` |
| Recent WhatsApp (`com.whatsapp`) | Needs the `sticker_audio` schema (sound-sticker era, 2.26.x / Nov 2026+). Not Business (`com.whatsapp.w4b`) or clones without editing `PKG` |
| Valid inputs | Real 512×512 WebP + real Ogg/Opus |

---

## Verified results

- ✅ Injected real sticker appears in **Favorites** with the sound badge.
- ✅ Official client **sends it with audio** (the send path joins `sticker_audio`).
- ✅ **Custom art + custom audio + arbitrary `hash_of_image_part`** → sent with audio.
- ✅ **Full custom packs** appear in the picker with tray icon and sound badges.
- ✅ **Batch injection** of multiple stickers per pack.
- ✅ **Same art in multiple packs** via implicit EXIF-nonce hash rotation.
- ✅ Recipients receive standard, native sound stickers.

---

## Ethical scope

This research deliberately stopped at **sticker creation**.

- The same "trust the local database" pattern almost certainly extends to **other media
  types and message records** — injecting fabricated messages or other media into the
  local stores is plausibly possible with the same access level. **That was intentionally
  never attempted or tested: it falls outside the ethical scope of this project**, which
  is about creating content, not fabricating conversations.
- Worth noting anyway: `msgstore.db` is a *journal*, not a send queue — rows planted
  there are local ghosts and are never transmitted. Sending only happens through the
  sticker/media picker pipelines, which is precisely the surface studied here.
- No WhatsApp server was attacked, no traffic was intercepted, no encryption was
  weakened, and no third party's device or data was involved. Root on your own phone
  already implies full trust over that phone; the finding is that WhatsApp extends that
  trust to *unvalidated content*, turning the official client into a sender for a
  feature it doesn't publicly expose.

---

## Roadmap: the app

I intend to release an **Android app soon** built on this technique, focused on two
legitimate user-facing features:

1. **Sticker backup** — including the **audio**, which WhatsApp never exports: saved
   sound stickers live only in private storage (`SavedStickerAudio/` + `stickers.db`),
   so today there is no official way to back them up.
2. **Sound-sticker pack creation** — an editor (image/video → WebP, record/trim → Opus)
   that builds packs and registers them so the **official WhatsApp client sends them
   natively**, with no unofficial protocol libraries or companion sessions.

The scripts in [`scripts/`](scripts/) are the working proof-of-concept backend for both
features. Stay tuned.

---

## Limitations & compatibility

- **Root-only.** This is not an attack vector against unrooted users.
- **Schema is hardcoded** and was mapped on one device/version; WhatsApp updates during
  the rollout may rename tables/columns and break the scripts. A production tool should
  introspect the schema at runtime.
- Some ROMs lack `sqlite3` (ship a static binary) or have stricter SELinux (may need
  `restorecon`).
- Older recipient clients render sound stickers as empty/unsupported messages —
  adoption is still partial.
- **ToS / ban risk is real.** Test with a secondary account. Backups are automatic;
  `--restore` rolls back.

---

## Acknowledgments

- This research was conducted by **GMB8281** with the assistance of
  **Qwen 4 Max**, which helped design the probes, interpret the database dumps, and
  build the injection tooling iteratively.
- Community reverse engineering of the sound-sticker wire format — notably
  **Baileys issue #2932** (Nov 2026) (https://github.com/WhiskeySockets/Baileys/issues/2932) and static APK analysis of the 2.26.x builds —
  provided the protocol groundwork.
- The official `WhatsApp/stickers` sample documented the EXIF pack-metadata format
  reused by the hash-rotation technique.

---

*If you build on this, keep it ethical: create, ~~play~~ , back up, and share — don't fabricate.*