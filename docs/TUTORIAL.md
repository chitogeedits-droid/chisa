# End-to-End Chisa Tutorial: Build, Test & Ship a Project

This tutorial walks through creating a Chisa package using the starter registry (`registry_seed/`), running it locally, checking types, and building standalone Python and JavaScript outputs.

## 1. Initialize a Project

```bash
chisa pkg init --name url_slug_tool
cd url_slug_tool
```

## 2. Install Starter Packages

```bash
chisa pkg add strkit "^1.0.0" --registry ../registry_seed --install
chisa pkg add statkit "^1.0.0" --registry ../registry_seed --install
```

## 3. Write `main.chisa`

```chisa
use "strkit" as sk
use "statkit" as st

struct Article
  title: str
  views: list[int]

  fn slug(self) -> str => sk.slugify(self.title)
  fn avg_views(self) -> float => mean(self.views)
  fn spread(self) -> float => round(st.std_dev(self.views), 2)
end

let a = Article("Hello Chisa Beta!", [100, 120, 180, 200])
say(a.slug(), a.avg_views(), a.spread())
```

## 4. Check, Format, Run, Audit & Build

```bash
chisa lint main.chisa
chisa fmt -w main.chisa
chisa run main.chisa
chisa pkg audit --registry ../registry_seed
chisa build main.chisa --target python -o dist/app.py
chisa build main.chisa --target js -o dist/app.js
```
