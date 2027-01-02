# App Traps

Read this for an app with a screen or saved data, at every depth. It is the short list the builder folds into the plan's `## Checks`, under the user action each one affects. The full list is `lifecycle/knowledge/product/corner-checklist.md`. Each line is a condition, then what must be true.

- **Script uses an element id or name**: the page has that element, checked in the page itself.
- **Two tabs open on data kept in the browser only**: each save reads the stored data again and applies only its own change; a save is refused only when both tabs changed the same item, and then what was typed is kept.
- **Edit open when the item is deleted in another tab**: leaves edit mode with a message; nothing is written to the missing item.
- **Storage unreadable, broken or full**: the page says so, never overwrites the saved data silently, and offers one way on, such as retry.
- **Message about a problem**: follows the current data and clears as soon as its cause is gone (item deleted).
- **Success message**: does not look like an error; colour and words both differ.
- **Impossible dates or years** (0050, 9999, 30 February): rejected with a message naming the field; never saved as valid.
- **Money**: whole minor units (cents, paise) with the currency shown; never floating point.
- **Empty, zero, negative, text or huge numbers**: each accepted or rejected with a message naming the field; totals never show NaN or a wrong sum.
- **Many items (about 2,000)**: adding one takes well under a second.
- **User text**: shown as plain text, never run or rendered as markup (a typed `<script>` shows as characters).
- **Phone width (360 px)**: every row action (Delete, Edit) stays visible and tappable, and nothing overflows or hides the main action.
- **Message on screen**: never covers content or buttons, also at phone width.
- **Double-click opening** (one person, own computer, no server): the page opens by double-click with no blank screen, so no module script that a local file cannot load. An app that needs a server has one obvious start file, and its page says what to do when opened without it.
- **First screen**: shows the main thing without scrolling.
- **Keyboard and labels**: every function works by keyboard, every field has a label, and status is never shown by color alone.
