# 3D Parkour Arena

Nová hra ve stejném repozitáři, tentokrát **3D parkour**. Běží v prohlížeči a používá **vlastní perspektivní 3D renderer na Canvas 2D** – žádné externí JS knihovny, žádné WebGL závislosti, takže funguje i offline a v Kubernetes bez CDN.

## Jak hrát

- `W/A/S/D` – pohyb (vpřed/dozadu + stranování)
- `SPACE` – skok, `SHIFT` – sprint
- Myš po kliknutí na obraz – otáčení kamery, nebo šipky `← → ↑ ↓`
- `R` – restart
- Na mobilu slouží tlačítka pod obrazem

Cíl: projet rozsáhlou trasou (**28 segmentů**, délka ~200 jednotek) a doběhnout k cíli (`CÍL`). Trasa obsahuje úzké trámy, schody, zdi, tunel se stísněným průchodem, tři pohyblivé plošiny a pohyblivou překážku. Po dopadu na plošinu s vlajkou `CP` (4 checkpoints) se tam vrátíš při pádu, ale čas běží dál. Po dokončení se tvůj čas odešle do sdíleného leaderboardu.

**Duchové:** po spuštění hry se připojíš ke sdílené relaci. Pozice ostatních hráčů se streamuje přes SSE a zobrazují se jako poloprůhledné postavy ve 3D (viditelné i přes překážky) a jako barevné tečky na minimapě. Hráč, který už doběhl, má u jména `✓`. Relace hráče vypráví po 6 s neaktivity.

## Spuštění

```bash
cd parkour
pip install -r requirements.txt
python app.py                 # http://localhost:5000
python -m unittest discover -s tests
```

Docker:
```bash
docker build -t parkour3d .
docker run --rm -p 5000:5000 parkour3d
```

## Kubernetes / GitHub

Workflow je v kořeni repozitáře: `.github/workflows/parkour.yml`. Po pushu do `main` (změny v `parkour/**`) sestaví obraz `ghcr.io/<user>/<repo>-parkour:latest`.

```bash
cd parkour/k8s
# uprav newName v kustomization.yaml na svuj GHCR obraz
kubectl apply -k .
kubectl port-forward svc/parkour3d 8081:80
# http://localhost:8081
```

Manifesty používají názvy `parkour3d`, takže mohou být nasazeny vedle první hry (`coin-rush`) bez konfliktu.

## API

| Metoda | Cesta | Popis |
|---|---|---|
| GET | `/` | 3D hra |
| GET | `/healthz` | health probe (počet online hráčů) |
| POST | `/api/join` | `{"name":"..."}` → `token`, `id` |
| POST | `/api/position` | `{"token":"...","x":0,"y":0,"z":2,"finished":false,"time":1.2}` |
| GET | `/api/ghosts?token=...` | SSE stream pozic ostatních hráčů |
| GET | `/api/times` | nejlepší časy |
| POST | `/api/times` | `{"name":"...","time":12.34,"deaths":0}` → `rank`, `times` |

## Poznámka k 3D

Renderer převádí 3D body do kamery (yaw + pitch), ořezává polygony u roviny `z = 0.25`, perspektivně je promítá a kreslí seřazené podle hloubky (malířský algoritmus). Světlo je simulované stínováním podle normály stěny + mlha podle vzdálenosti. Fyzika zahrnuje gravitaci, skok (i s coyote time), detekci dopadu na plošinu, boční kolize a tři pohyblivé plošiny. Duchové se kreslí až po geometrii, proto jsou viditelní i „skrz" zdi.
