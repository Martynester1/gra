# 3D Parkour Arena

Nová hra ve stejném repozitáři, tentokrát **3D parkour**. Běží v prohlížeči a používá **vlastní perspektivní 3D renderer na Canvas 2D** – žádné externí JS knihovny, žádné WebGL závislosti, takže funguje i offline a v Kubernetes bez CDN.

## Jak hrát

- `W/A/S/D` – pohyb (vpřed/dozadu + stranování)
- `SPACE` – skok, `SHIFT` – sprint
- Myš po kliknutí na obraz – otáčení kamery, nebo šipky `← → ↑ ↓`
- `R` – restart
- Na mobilu slouží tlačítka pod obrazem

Cíl: přeskočit mezery mezi plošinami, překonat zeď, chytit pohyblivou plošinu a doběhnout k cíli (`CÍL`). Po dopadu na plošinu s vlajkou `CP` se uloží checkpoint – po pádu se tam vrátíš, ale čas běží dál. Po dokončení se tvůj čas odešle do sdíleného leaderboardu.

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
| GET | `/healthz` | health probe |
| GET | `/api/times` | nejlepší časy |
| POST | `/api/times` | `{"name":"...","time":12.34,"deaths":0}` → `rank`, `times` |

## Poznámka k 3D

Renderer převádí 3D body do kamery (yaw + pitch), ořezává polygony u roviny `z = 0.25`, perspektivně je promítá a kreslí seřazené podle hloubky (malířský algoritmus). Světlo je simulované stínováním podle normály stěny + mlha podle vzdálenosti. Fyzika zahrnuje gravitaci, skok, detekci dopadu na plošinu, boční kolize a pohyblivou plošinu.
