# Coin Rush Arena

Jednoduchá **multiplayer** hra v Pythonu (Flask) pro více hráčů najednou. Hráči se v prohlížeči pohybují po aréně, sbírají mince (1–3 body), občas se objeví zlatá mince za 10 bodů a při vzájemné kolizi si hráči kradou 1 bod. Server je autoritativní, stav se klientům streamuje přes **Server-Sent Events**. Běží na portu **5000**.

## Struktura

```
.
├── app.py                     # server + herní logika + REST/SSE API
├── index.html                 # kompletní klientská hra (canvas, ovládání)
├── requirements.txt
├── Dockerfile                 # python:3.12-slim, gunicorn, user 10001
├── k8s/
│   ├── deployment.yaml
│   ├── service.yaml
│   └── kustomization.yaml
├── .github/workflows/docker.yml   # build a push do GHCR
└── tests/test_smoke.py
```

## 1. Lokální spuštění

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py            # http://localhost:5000
python -m unittest discover -s tests
```

Otevři `http://localhost:5000` ve dvou oknech/prohlížečích – uvidíš oba hráče v jedné aréně. Ovládání: `WASD` / šipky nebo mobilní tlačítka.

## 2. Docker

```bash
docker build -t coin-rush .
docker run --rm -p 5000:5000 coin-rush
curl localhost:5000/healthz
```

## 3. GitHub → GHCR → Kubernetes

1. Vytvoř repozitář na GitHubu a nahraj tento adresář (`git init && git add . && git commit -m init && git remote add origin ... && git push -u origin main`).
2. Workflow `.github/workflows/docker.yml` po pushu na `main` sestaví obraz a odešle ho do GitHub Container Registry: `ghcr.io/<tvůj-user>/<repo>:latest`. Obraz je veřejný/privátní podle nastavení repozitáře; u privátního je třeba `imagePullSecrets`.
3. Uprav `k8s/kustomization.yaml` – nahraď `YOUR_USERNAME` (případně celou cestu k obrazu).

```bash
cd k8s
kubectl apply -k .
kubectl get pods,svc -l app=coin-rush
kubectl port-forward svc/coin-rush 8080:80
# http://localhost:8080
```

Kontrola stavu: `kubectl rollout status deployment/coin-rush`.

### Přístup zvenčí (Ingress – volitelné)

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: coin-rush
spec:
  ingressClassName: nginx
  rules:
    - host: hra.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: coin-rush
                port:
                  number: 80
```

### GitOps (ArgoCD / Flux)

Adresář `k8s/` je připravený jako kustomize aplikace – v ArgoCD vytvoř Application se `source.path: k8s` a `source.repoURL` odkazujícím na tvůj GitHub repozitář. Flux použije `Kustomization` se stejnou cestou.

## 4. API

| Metoda | Cesta | Popis |
|---|---|---|
| GET | `/` | html hra |
| GET | `/healthz` | health/readiness probe |
| POST | `/api/join` | `{"name":"Jmeno"}` → `token`, `id` |
| POST | `/api/move` | `{"token":"...","dx":1,"dy":0}` |
| GET | `/api/state?token=...` | jednorázový stav + `you` |
| GET | `/api/events?token=...` | SSE stream stavu (každých 250 ms) |
| POST | `/api/leave` | odebrání hráče |

## 5. Důležité o škálování

Stav hry je v paměti jednoho procesu, proto má Deployment `replicas: 1` a gunicorn `1 worker` s `16 gthread` vlákny (SSE spojení drží vlákno). Služba přes `sessionAffinity: ClientIP` **nestačí** pro sdílený stav. Pokud bys chtěl více replik, přesuň stav do Redisu (nebo použij WebSocket + Redis pub/sub) a pak repliky navyš.

Hráč je automaticky odebrán po 120 s neaktivity (SSE heartbeat počítá jako aktivitu).
