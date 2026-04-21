# AI Short-Form Video Editor — Refined Build Plan
*Updated after 6 open decisions answered. Supersedes v1.*

---

## What changed from v1

The original plan outputs **FCP7 XML → Premiere**. That's been replaced.

After your answers and the discovery of the existing Remotion Claude Code skill, the new output is a **Remotion TypeScript composition → rendered MP4**. This removes the Premiere dependency entirely, keeps captions in editable source code, and lets us build directly on the rendering infrastructure the Remotion skill already teaches Claude.

---

## The 6 decisions, baked in

| # | Decision | What it means architecturally |
|---|----------|-------------------------------|
| 1 | **Editable caption track** | Captions are Remotion `<Subtitle>` React components. Edit the `.tsx`, re-render. No re-transcription needed. |
| 2 | **B-roll library exists** | Skill reads `BROLL_DIR` from config. Planner matches transcript keywords → b-roll filenames. Embeddings upgrade later. |
| 3 | **Music library** | Skill reads `MUSIC_DIR`. BPM + energy analysis picks the best fit, or user specifies a filename. |
| 4 | **Editor-only — video already recorded** | Skill never writes hook copy. Its job: find the best *entry cut*, not invent content. The hook is in the footage. |
| 5 | **Extract style guide once** | Run one-time extraction from your example videos → `references/style-guide.md`. Reused on every job. Refresh command available. |
| 6 | **Wrong cut = dealbreaker** | Every viral-moment / cut decision has a confidence score. Below threshold → skill **pauses and shows candidates** before committing. No silent wrong guesses. |

---

## Architecture

```
footage/  ──────────────────────────────────────────────────────┐
                                                                 ▼
                                              [1] transcribe.py (Whisper)
                                                       │
                                              [2] scene_detect.py (PySceneDetect)
                                                       │
                                              [3] audio_peaks.py (librosa)
                                                       │
                                              [4] Claude planner
                                              (style-guide.md + transcript + scenes)
                                                       │
                                              edl.json (Edit Decision List)
                                              ┌────────┘
                                              │  each cut has:
                                              │    clip, in_tc, out_tc
                                              │    confidence (0-1)
                                              │    caption_text
                                              │    broll_overlay? (filename)
                                              │    music_track? (filename)
                                              └────────┐
                                                       ▼
                                         [5] CONFIDENCE GATE
                                         Any cut < 0.85 → pause,
                                         show candidates, wait for approval
                                                       │
                                              [6] render_composition.py
                                              Writes Remotion TSX from edl.json
                                                       │
                                              [7] npx remotion render
                                              → output.mp4
```

---

## Remotion as the rendering layer

The existing Remotion Claude Code skill (`npx skills add remotion-dev/skills`) teaches Claude the composition structure, timing primitives, and render pipeline. We build *on top* of it — we don't replace it.

What the Remotion skill already handles:
- `Root.tsx` / `Composition` structure
- Frame timing + `useCurrentFrame()` patterns
- `npx remotion render` pipeline

What we add specifically for footage editing:

```tsx
// Editing existing clips — Remotion's <Video> supports this natively
<Series>
  <Series.Sequence durationInFrames={clip.durationFrames}>
    <Video
      src={clip.path}
      startFrom={clip.inFrame}    // trim start
      endAt={clip.outFrame}       // trim end
    />
    {clip.caption && (
      <Subtitle
        text={clip.caption}
        style={styleGuide.captionStyle}
      />
    )}
  </Series.Sequence>

  {clip.broll && (
    <Series.Sequence durationInFrames={clip.broll.durationFrames}>
      <AbsoluteFill>
        <Video src={clip.broll.path} />
      </AbsoluteFill>
    </Series.Sequence>
  )}
</Series>

// Music under everything
<Audio src={selectedTrack} volume={0.15} />
```

Captions live in the `.tsx` source — editable any time. Re-run `npx remotion render` after any edit.

---

## Skill folder structure

```
viral-shortform-editor/
├── SKILL.md                    # Entry point — dispatches by content type
├── config.md                   # FOOTAGE_DIR, BROLL_DIR, MUSIC_DIR, thresholds
├── references/
│   ├── style-guide.md          # Extracted once from your examples (pacing, cuts, captions)
│   ├── talking-head.md         # Workflow: transcript-driven talking head
│   ├── podcast-clips.md        # Workflow: viral-moment finder on long-form
│   ├── broll-vlog.md           # Workflow: music-driven b-roll cutting
│   └── confidence-gate.md      # How to surface cut candidates for approval
├── scripts/
│   ├── transcribe.py           # Whisper wrapper → word-level JSON
│   ├── scene_detect.py         # PySceneDetect → scenes JSON
│   ├── audio_peaks.py          # librosa → energy beats JSON
│   ├── broll_match.py          # keyword → b-roll filename matcher
│   ├── music_pick.py           # BPM / energy → music track picker
│   ├── plan_edit.py            # Claude planner → edl.json with confidence scores
│   ├── render_composition.py   # edl.json → Remotion .tsx composition file
│   └── extract_style_guide.py  # One-time: watch examples → style-guide.md
└── templates/
    ├── Composition.tsx.jinja   # Remotion composition template
    ├── Subtitle.tsx            # Styled caption component (matches style-guide)
    └── BrollOverlay.tsx        # B-roll stacking component
```

---

## Content-mode branches

### Talking head (Phase 1 — build first)
Transcript-driven. Claude reads the word-level Whisper output, trims silences and filler words, cuts on natural breath pauses (not mid-word), stacks b-roll at keyword hits from `BROLL_DIR`. Captions word-by-word or phrase-by-phrase per `style-guide.md`.

Confidence scoring: each silence trim and each cut gets a score. Anything that removes more than ~0.5s of non-silence audio, or cuts mid-sentence, flags for approval.

### Podcast clip extraction (Phase 2)
Scan transcript for: topic shifts, emotional spikes (audio energy + exclamation in text), quotable standalone lines, question-then-answer arcs. Score each candidate 0–1. Present top 3 candidates ranked, wait for approval before cutting. User picks winner, skill cuts and adds captions.

### B-roll / vlog — music-driven (Phase 3)
Least structurally determined. BPM detection on the chosen music track → beat grid. Cuts snap to beats. Pacing curve: slow at open, accelerate through middle, land on beat at end. Hardest mode — build last.

---

## Style guide extraction (one-time)

Run `extract_style_guide.py` pointing at your 3–5 best-performing example videos. Script + Claude together extract:

- Average clip duration (with pacing curve — where it speeds up)
- Cut style (hard cut / J-cut / L-cut frequency)
- Caption conventions: font weight, position, color, word-emphasis style, animation (pop vs. slide)
- B-roll frequency and average duration
- Best entry cut pattern (what frame does the real content start on)
- Music feel: genre bucket, BPM range, energy arc

Output: `references/style-guide.md` — you review and approve once, then every job uses it.

To refresh: drop new example videos and run `extract_style_guide.py --update`.

---

## Confidence gate — the dealbreaker defense

Every cut decision in `edl.json` carries:
```json
{
  "cut_type": "silence_trim",
  "in_tc": "00:00:04.21",
  "out_tc": "00:00:05.83",
  "confidence": 0.91,
  "reason": "1.6s silence, no audible breath, filler 'um' removed"
}
```

`CONFIDENCE_THRESHOLD` in `config.md` (default: 0.85).

Before `render_composition.py` runs, the gate script checks all decisions. If any fall below threshold, it **stops** and presents a numbered list:

```
⚠️  3 cuts need your approval before rendering:

[1] 00:01:23 – 00:01:26 (confidence 0.71)
    Reason: mid-sentence pause, could be intentional emphasis
    Options: (k)eep cut | (r)estore | (h)ear clip

[2] ...

Approve all? (y/n/review)
```

Nothing renders until you clear the gate. This is the architecture answer to "dealbreaker."

---

## Phased build

### Phase 1 — Talking head, end-to-end
Whisper → silence trim → captions → Remotion TSX → rendered MP4. No b-roll, no music. Test on 2–3 of your real videos. Nail the Remotion composition template first.

### Phase 2 — Style guide + b-roll + music
Run `extract_style_guide.py` on your examples. Wire `broll_match.py` and `music_pick.py`. Captions now match your style.

### Phase 3 — Podcast clip extraction
Viral-moment finder. Confidence gate is critical here — wrong moment pick = dealbreaker.

### Phase 4 — B-roll / vlog mode
Music-driven cutting. Beat grid + PySceneDetect for natural cut points.

### Phase 5 — Eval loop
Run skill-creator evals on 5 test videos. Compare output to your manual edits. Iterate `style-guide.md` until quality holds consistently.

---

## What to do next

1. **Drop your example videos** into the `AI Video Editor/examples/` folder so we can run style guide extraction.
2. **Drop a source video** to test Phase 1 against — a talking-head clip you've already edited manually is ideal (we can compare).
3. **Confirm your paths**: where is your b-roll library? Where is your music library? (Exact folder paths so we write `config.md` correctly.)
4. **Install the Remotion skill** if not already: `npx skills add remotion-dev/skills` in your project directory.

Then I scaffold Phase 1 — the full talking-head pipeline — and we run it on your test video.

---

## Technical notes

- Remotion's `<Video>` component accepts local file paths and supports `startFrom` / `endAt` for frame-accurate trimming. This is how we cut existing footage — no FFmpeg pre-cutting needed.
- Whisper runs locally via `openai-whisper` pip package. Word-level timestamps require `--word_timestamps True`. Model size: `medium` is the right speed/accuracy tradeoff for this use case.
- PySceneDetect's `ContentDetector` works well on talking-head footage. Vlog/handheld footage needs threshold tuning — we'll calibrate on your clips.
- librosa's `onset_strength` + `beat_track` for music-driven cutting. For talking-head, we use `rms` energy for silence detection.
- All Python dependencies installable in the Cowork shell sandbox: `pip install openai-whisper scenedetect librosa ffmpeg-python Jinja2 --break-system-packages`
- Remotion renders at whatever FPS/resolution you specify in the composition. Default: 1080x1920 (vertical), 30fps, for Reels/Shorts.
