# Korean interface review

This utility requires a checkout with the multilingual frontend already installed. It expects frontend/src/i18n/locales/en.json, ko.json in the same directory and the locale-aware frontend/scripts/rag-i18n.cjs scanner. The utility alone does not install the multilingual frontend.

From the repository root, run

```sh
node tools/korean-review/apply.cjs
npm --prefix frontend run i18n:check
```

The installer updates matching Korean labels and adds a review check to the scanner. It saves the previous dictionary, scanner and review.json in a timestamped frontend/.ko-review-* directory. Keep these backups out of commits.

Review flagged entries manually. Technical names can be valid English. Check the Korean sidebar and Retrieval Lab in the browser and confirm that switching locales preserves the selected profiles and numeric settings.
