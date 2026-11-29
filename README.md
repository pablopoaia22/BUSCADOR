# 🎮 Buscador de PS5 — alerta por e-mail

Robô que roda sozinho no GitHub, 24 horas por dia, procurando **console PS5** em 8 lojas e
mandando **e-mail na hora** quando encontra uma oferta dentro das regras:

| Regra | Total pago no parcelado | Parcelas sem juros |
|---|---|---|
| 1 | abaixo de **R$ 4.000** | **15x ou mais** (15 a 21x) |
| 2 | abaixo de **R$ 3.500** | **12x ou mais** |

> O robô compara o **total pago no parcelado** (ex.: 21 × R$ 190,43 = R$ 3.999,03), não o preço do Pix.
> Muitas lojas cobram mais caro no cartão do que no Pix, então um PS5 de R$ 3.700 no Pix pode passar de R$ 4.000 no parcelado.

**Lojas:** Mercado Livre, Amazon, Magazine Luiza, Casas Bahia, Pontofrio, KaBuM!, Americanas e Carrefour.

**Como funciona:** abre cada loja num Chrome de verdade (sem janela), lê os cards de produto, descarta
acessórios (controle, VR2, Portal, jogos, capas, usados, indisponíveis…) e confere o parcelamento.
Se o card não mostra parcelas suficientes mas o preço está abaixo de R$ 4.000, ele abre a página do produto
para ver se há mais parcelas sem juros lá. Faz uma varredura completa a cada ~3 minutos.

---

## Passo a passo (uns 10 minutos)

### 1. Criar a senha de app do Gmail
O robô precisa de uma **senha de app** (não é a sua senha normal do Gmail).

1. A conta Google precisa estar com a **verificação em duas etapas** ligada
   (Conta Google → Segurança → Verificação em duas etapas).
2. Abra **https://myaccount.google.com/apppasswords**
3. Dê um nome (ex.: `Buscador PS5`) e clique em **Criar**.
4. Copie a senha de 16 letras que aparecer (pode copiar com os espaços, o robô remove).

### 2. Criar o repositório no GitHub
1. GitHub → **New repository** → nome `buscador-ps5`.
2. Marque **Public** (público). Em repositório público o GitHub Actions é **gratuito e ilimitado**.
   Em repositório privado a conta gratuita tem só 2.000 min/mês, que este robô gasta em ~1 dia e meio.
   *Público é seguro:* o e-mail e a senha ficam nos Secrets (ninguém vê). Só o código e os logs ficam visíveis.
3. Suba **todos** os arquivos deste zip, inclusive a pasta **`.github`**
   (*Add file → Upload files* e arraste o conteúdo da pasta).
   Confira se aparece o arquivo `.github/workflows/buscador.yml` no repositório.

### 3. Cadastrar os Secrets (e-mail e senha)
No repositório: **Settings → Secrets and variables → Actions → New repository secret**. Crie os três:

| Nome | Valor |
|---|---|
| `EMAIL_REMETENTE` | o Gmail que vai enviar (o mesmo da senha de app) |
| `EMAIL_SENHA_APP` | a senha de app de 16 letras |
| `EMAIL_DESTINO` | onde você quer receber (pode ser o mesmo; para vários, separe por vírgula) |

### 4. Testar
Na aba **Actions** → **Buscador de PS5** → **Run workflow**:

1. Escolha **`teste-email`** → Run. Em ~1 minuto chega o e-mail "✅ Teste do Buscador PS5".
   (Se não chegar, veja a caixa de spam e marque como "não é spam".)
2. Escolha **`varredura-unica`** → Run. Ao terminar, clique na execução: o **Summary** mostra
   quantos cards e PS5 ele leu em cada loja e os mais baratos do momento.

### 5. Pronto
A partir daí ele roda sozinho (o agendamento dispara a cada 20 min e cada execução monitora por 25 min,
então fica ligado direto). Você recebe:

- 🚨 **Alerta imediato** com botão **COMPRAR AGORA** quando achar oferta dentro das regras.
  A mesma oferta só é repetida se baixar de preço, ganhar mais parcelas ou após 6 h.
- ⚠️ **Aviso** se alguma loja bloquear o robô ou mudar o site (depois de ~8 varreduras seguidas falhando).
- 🎮 **Resumo diário às 8h** com a situação de cada loja e os PS5 mais baratos vistos — serve de prova de que está vivo.

---

## Mudar as regras
Edite o `config.json` direto no GitHub (ícone do lápis) e salve. Exemplos:
- `"preco_maximo": 3800` → muda o teto.
- `"parcelas_minimas": 18` → exige mais parcelas.
- `"lojas_ativas"` → tire uma loja da lista para desligá-la.
- `"intervalo_entre_varreduras_min": 3` → tempo entre varreduras.

## Avisos honestos
- **Bloqueio:** lojas grandes às vezes bloqueiam acessos vindos de servidores (o GitHub usa servidores da Microsoft).
  O robô detecta isso e avisa por e-mail qual loja parou, e o resumo diário mostra o estado de cada uma.
  As outras continuam funcionando.
- **Atraso do GitHub:** o agendamento do GitHub às vezes atrasa alguns minutos em horário de pico.
- **Condições especiais:** parcelamentos tipo "20x nos Cartões Carrefour" ou "no cartão Magalu" exigem o cartão da loja —
  o e-mail mostra a condição. Sempre confira o valor no carrinho antes de pagar.
- **60 dias:** o GitHub desliga agendamentos de repositórios públicos parados há 60 dias; o robô faz um commit
  automático a cada 45 dias para evitar isso.
- Se uma loja mudar o layout do site, ajuste os seletores dela em `buscador/lojas.py`.

## Rodar no seu computador (opcional)
```
pip install -r requirements.txt
python -m playwright install chromium
set EMAIL_REMETENTE=seu@gmail.com
set EMAIL_SENHA_APP=xxxxxxxxxxxxxxxx
python -m buscador --uma-vez
```
Testes: `python -m pytest tests/test_analise.py` e `python tests/teste_ponta_a_ponta.py`
(este último precisa de `pip install aiosmtpd pytest`).
