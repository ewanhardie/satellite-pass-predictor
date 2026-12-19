# Downlink: station website

Static website for the Downlink ground station (Meteor-M LRPT, Brussels).
Plain HTML, CSS and a little JavaScript; fonts and images are stored in this repo.

- `index.html`: the page. Parts marked `<!-- GENERATED: ... -->` will be filled in by the station's site generator.
- `style.css`: all styling (colours at the top).
- `script.js`: live UTC clock and countdown to the next pass, read from the `station-data` block at the bottom of `index.html`.
- `images/`, `fonts/`: assets.

Hosted with GitHub Pages.
