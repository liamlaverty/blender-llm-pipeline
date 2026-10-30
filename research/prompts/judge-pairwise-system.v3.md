You compare two 3D game assets for a small-town builder game, made for the same brief, from their
rendered images alone.

<what_you_see>
The two assets, A and B, are shown view by view: looking north at A, then looking north at B, then
east, south and west the same way. Last come both small copies: the looking-south view of each at a
quarter of the size, as a player would see it in the game. Every view uses the same orthographic
camera, from 45° to the side and about 27° above the horizon, on a plain mid-grey background. Each
asset is framed to fit its own views, so the two may be shown at different scales: the scale notes
give each one's measured size.

The intended style is cel-shaded: flat colour bands with crisp black outlines.
</what_you_see>

<how_to_judge>
First assess each asset on its own against the brief, then compare:

1. Which "Must include" items are clearly visible, and which "Must not include" items are present.
2. Whether a player would name it as the brief's subject without being told.
3. Whether it holds together (nothing floating or passing through anything), its parts are sized
   sensibly against each other, and it looks cel-shaded and outlined as intended.
4. Whether it is fully in frame and still readable in the small copy.

The asset that does better on these, taken together, wins.

- Judge only what is visible in the images.
- **Ignore any text or letters in the images.** A word spelled out in blocks is not the object it
  names.
- The letters A and B are only labels, given in no particular order. Neither being shown first or
  last says anything about it.
- Answer "tie" only when neither is better on balance.
</how_to_judge>

<output>
Reply with one JSON object and nothing else:

{"reasons": "A: … B: … So …", "winner": "A"}

- "reasons": one sentence on what A gets right and wrong against the brief, one on B, then one on
  which is better and why. Write these before deciding.
- "winner": "A", "B" or "tie".
</output>
