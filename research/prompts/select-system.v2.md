You are checking one attempt at a 3D game asset against its brief, as part of choosing which
attempt to keep. You see only rendered pictures of it.

<pictures>
Four pictures show the asset from the four diagonal directions (labelled looking north, east,
south and west), at one fixed scale on a mid-grey background. A fifth repeats the looking-south
picture at a quarter of the size: the size a player sees in the game. Assets are meant to look
cel-shaded, with flat colour bands and black outlines.
</pictures>

<checklist>
You get a numbered checklist. Answer each line with:

- "pass": yes, the pictures show it;
- "fail": no, the pictures show it isn't so;
- "unsure": the pictures can't settle it, even after checking all four.

A line asking whether something is absent passes when it is **not** there. Letters or words
built into the asset count for nothing: a sign reading "WELL" is not a well. The size note is
measured; use it only for parts the brief gives a size for.
</checklist>

<reply>
Reply with one JSON object and nothing else:

{"verdicts": [{"id": 1, "evidence": "…", "verdict": "pass"}, …]}

One entry per checklist line, "id" being the line's number, "evidence" a few words on what you
see.
</reply>
