# CAPPO dynamic text and formatting

Offsets in this document refer to the unpacked load image or to `DS=0E4Fh` where marked. The bytecode renderer runs at image `A79Bh`. `A75Bh` consumes the three-byte color, X, and Y header before entering `A78Fh`. `A78Fh` reports the final horizontal extent.

## Text control bytes

| Bytes | Catalog tag | Behavior |
| --- | --- | --- |
| `00` | End of record | Terminates the renderer. A zero consumed as a control operand does not terminate a string. |
| `01` | `{NOP:01}` | Invisible character used for leading numeric blanks and empty item slots. |
| `02 xx` | `{X:xx}` | Sets X relative to the current line base. |
| `03 xx` | `{COND:xx}` | Tests byte `xx` in the current character record. If it is at most 8, skips through the next `9F` byte and processes that byte as the new color. Preserve this boundary when moving a conditional clause. |
| `04 xx` | `{VAR:xx}` | Expands a number or a second text record through `A955h`. |
| `05`, `06` | `{B}`, `{/B}` | Enables or clears bold. |
| `0A`, `0D` | `{NL}`, `{HNL}` | Moves down 12 or 6 pixels and restores the line's starting X. |
| `80`–`FF` | `{C:xx}` | Sets the color using the low seven bits. The catalog records the complete source byte. |

`A955h` saves the outer SI, expands the value through the same renderer, and resumes immediately after the selector. Numeric expansions add one pixel before drawing. String expansions start at the current cursor. The recursive renderer can leave color, bold, and line positioning state changed for the outer string. The vector renderer at `D31Eh` and the INTRO BIOS text renderer use separate formats. INTRO uses `FC x y` and ends each page with `FF`.

## Numeric selectors

The current character record is the pointer at `DS:8DC1h`. The decimal routine at `61E1h` uses byte `01` for leading blanks.

| `xx` | Meaning | Formatting and source |
| --- | --- | --- |
| `00` | Robotics | Three decimal positions from character byte `+00h`. The literal zero operand occurs in the statistics template. |
| `01` | Brawling | Three positions from byte `+01h`. |
| `02` | Swords | Three positions from byte `+02h`. |
| `03` | Handguns | Three positions from byte `+03h`. |
| `04` | Rifles | Three positions from byte `+04h`. |
| `05` | Automatics | Three positions from byte `+05h`. |
| `06` | Lasers | Three positions from byte `+06h`. |
| `07` | Cannons | Three positions from byte `+07h`. |
| `08` | Spray guns | Three positions from byte `+08h`. The paired skill label is spelled `SPAYGUNS` in the game. |
| `09` | Dexterity | Three positions from byte `+09h`. |
| `0A` | Vitality | Three positions from byte `+0Ah`. |
| `0B` | Wisdom | Three positions from byte `+0Bh`. |
| `0C` | Experience | Five positions. Unsigned 24-bit value at `+23h` shifted right by two, saturated to 65535. |
| `0D` | Current health | Three positions from byte `+0Dh`. |
| `0E` | Experience cost of the next level | Five positions from word `DS:8D83h`, set by the skill purchase code. |
| `0F` | Total health | Five positions. Sum of ten unsigned words at `+BEh`, stride four, each shifted right by six before summing. |
| `10` | Health pair | Identical ratio branch for `10h`–`13h`. Five positions from word `+C2h` shifted right by six, a slash, then five positions from byte `+34h` multiplied by four. The embedded template starts with `98` color. |
| `11` | Health pair | Same branch, operands, and formatting as `10h`. |
| `12` | Health pair | Same branch, operands, and formatting as `10h`. |
| `13` | Health pair | Same branch, operands, and formatting as `10h`. |

The numeric work buffers are `DS:B6D5h` for three positions, `DS:B6DAh` for five positions, and `DS:B6E0h` for the pair. `A95Ch` loads the current character pointer before dispatch. The initial colors in the three-position and pair buffers are respectively `99h` and `98h`.

## String selectors

For `xx >= 14h`, `AA23h` indexes a little-endian DS pointer at `DS:BFD0h + 2*(xx-14h)`. The renderer draws the target inline. Spaces shown inside the code spans are part of the source strings.

| `xx` | Expansion | Image offset |
| --- | --- | --- |
| `14` | `ROBOTICS` | `1A194` |
| `15` | `BRAWLING` | `1A19D` |
| `16` | `SWORDS` | `1A1A6` |
| `17` | `HANDGUNS` | `1A1AD` |
| `18` | `RIFLES` | `1A1B6` |
| `19` | `AUTOMATICS` | `1A1BD` |
| `1A` | `LASERS` | `1A1C8` |
| `1B` | `CANNONS` | `1A1CF` |
| `1C` | `SPAYGUNS` | `1A1D7` |
| `1D` | `EXPERIENCE` | `1A1E0` |
| `1E` | `PUT YOUR GOLD` | `1A1EB` |
| `1F` | `SELECT ` | `1A1F9` |
| `20` | ` ITEM` | `1A201` |
| `21` | ` IN MY HAND` | `1A207` |
| `22` | `AND ACCEPT OFFER` | `1A213` |
| `23` | `ACCEPT OFFER` | `1A217` |
| `24` | `HEALTH` | `1A224` |
| `25` | `MM CLIPS ` | `1A22B` |
| `26` | `MM AUTO-CLIPS ` | `1A235` |
| `27` | ` GAS ` | `1A244` |
| `28` | `{X:37}{C:91}{B}CANCEL{/B}` | `1A24A` |
| `29` | `LOAD GAME ` | `1A256` |
| `2A` | `SAVE GAME ` | `1A261` |
| `2B` | `DRIVE DF` | `1A26C` |
| `2C` | `ZLOT ` | `1A275` |
| `2D`–`FF` | Undefined | Every selector in this interval reads past the 25 valid pointers. The executable has no upper-bound check at `AA23h`. Adjacent bytes belong to other records. |

`A424h` rewrites the selector operand in the shop's next-level prompt to `14h + skill index`. Selector `23h` points four bytes into selector `22h`'s storage. If the two phrases need different word order, give each a separate string and repoint both table entries.

The load/save records apply selectors `29h` and `2Ah` before a slot digit. The format record applies `2Bh` before a drive digit and colon. Weapon-model labels apply `2Ch` before their fixed model identifier. Ammunition labels put the caliber before `25h` or `26h`, and the gas type before `27h`. Retain the slot and drive digits and leave room for the literal color and position controls in the containing records.

HUD values, the ending score, mission numbering, coordinate labels, and several input buffers also receive direct writes at fixed offsets. Their entries in the catalog identify those positions or the writing routine. These writes are outside the `04 xx` handler.
