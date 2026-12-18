# ShortB3

Site estático que acompanha o saldo em aberto de empréstimo de ativos (aluguel) da B3: ações, FIIs, ETFs, BDRs e units.
Os dados são atualizados todo dia por um workflow do GitHub Actions, e o site é servido pelo GitHub Pages. Custo: zero.

## Publicar

1. Crie um repositório no GitHub e envie todo o conteúdo desta pasta (inclusive `.github/`).
2. **Settings → Actions → General → Workflow permissions**: marque *Read and write permissions*.
3. **Actions → Atualizar dados da B3 → Run workflow** com `days = 400` para montar o histórico inicial.
   Se a B3 não servir tanto histórico, o script salva o que conseguir e completa nos dias seguintes.
4. **Settings → Pages**: Source = *Deploy from a branch*, branch `main`, pasta `/ (root)`.
5. Pronto. Para usar domínio próprio, configure em Settings → Pages → Custom domain.

Depois disso o workflow roda sozinho de segunda a sexta (19h30 e 9h, horário de Brasília) e guarda o histórico em `data/history.json`.

## Ajustes

Em `scripts/update.py`:
- `MIN_BALANCE`: ativos que nunca passaram desse saldo (R$) saem do histórico, para o site ficar leve.
- `MAX_DAYS`: quantidade de pregões guardados (260 ≈ 1 ano).
- `ETF_PREFIX` e `UNITS`: listas usadas para separar ETFs e units dos FIIs, já que todos terminam em 11.
  O log do workflow mostra os valores da coluna `TYPE` que a B3 envia; use-os para refinar a classificação.

## Testar localmente

    pip install -r requirements.txt
    python scripts/update.py --days 10
    python -m http.server   # abra http://localhost:8000

Sem `data/history.json`, o site mostra dados de demonstração (com aviso na tela).
