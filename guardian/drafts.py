"""Bilingual (English / Korean) draft templates used by replay mode.

Tone and settlement rail come from the user profile, which is how the same event
produces visibly different drafts for different users. In live mode the LLM writes
its own drafts; these templates are only the deterministic replay path.
"""

from __future__ import annotations

CHAINS = {"base": "Base", "solana": "Solana", "ethereum": "Ethereum", "arbitrum": "Arbitrum", "tron": "Tron"}
CHAINS_KO = {"base": "베이스(Base)", "solana": "솔라나(Solana)", "ethereum": "이더리움", "arbitrum": "아비트럼", "tron": "트론"}

LINK_EN = "[DalloPay payment link — created only after you approve this draft]"
LINK_KO = "[달로페이 결제 링크 — 이 초안을 승인한 뒤에만 만들어요]"


def chain_name(chain: str) -> str:
    return CHAINS.get((chain or "").lower(), chain or "?")


def _voice(profile: dict, name: str) -> dict:
    me = profile.get("display_name", "Mina")
    if profile.get("tone") == "formal":
        return {"hi": f"Dear {name},", "bye": f"Kind regards,\n{me}",
                "hi_ko": f"{name}님께,", "bye_ko": f"감사합니다.\n{me} 드림"}
    first = name.split()[0] if name and not name.startswith("@") else name
    return {"hi": f"Hi {first},", "bye": f"Thanks so much!\n{me}",
            "hi_ko": f"안녕하세요 {name}님 :)", "bye_ko": f"늘 감사해요!\n{me}"}


def _rail(profile: dict) -> tuple[str, str]:
    asset, chain = profile.get("preferred_asset", "USDC"), profile.get("preferred_chain", "base")
    return f"{asset} on {chain_name(chain)}", f"{CHAINS_KO.get(chain, chain)} 네트워크의 {asset}"


def invoice(event: dict, profile: dict, ledger: dict, client: dict, milestone: dict) -> str:
    v = _voice(profile, client["contact_name"])
    rail_en, rail_ko = _rail(profile)
    ref = f"{event['data']['agreement_ref']}/{milestone['id']}"
    amt = milestone["amount_usd"]
    return f"""# Invoice draft — {client['name']} · {ref}

**Bill to:** {client['name']} ({client['contact_email']})
**Item:** {milestone['title']} ({ref})
**Amount:** ${amt:,.2f} USD, payable in {rail_en}
**Terms:** Net 14 from the send date
**Payment:** {LINK_EN}

## English
{v['hi']}

Thanks for approving milestone {milestone['id']} of {event['data']['agreement_ref']}. Here is the invoice for
"{milestone['title']}" — ${amt:,.2f}, payable in {rail_en} via the link below.

{LINK_EN}

{v['bye']}

## 한국어
{v['hi_ko']}

{event['data']['agreement_ref']} {milestone['id']} 단계("{milestone['title']}") 승인 감사합니다.
청구 금액은 ${amt:,.2f}이고, 아래 링크로 {rail_ko}로 결제하실 수 있어요.

{LINK_KO}

{v['bye_ko']}
"""


def reminder(profile: dict, client: dict, inv: dict, days: int) -> str:
    v = _voice(profile, client["contact_name"])
    rail_en, rail_ko = _rail(profile)
    owed = inv["outstanding_usd"]
    soft = "Just a gentle nudge" if profile.get("tone") != "formal" else "This is a courteous reminder"
    return f"""# Payment reminder draft — {client['name']} · {inv['invoice_id']}

## English
{v['hi']}

{soft} that invoice {inv['invoice_id']} ({inv['reference']}, ${inv['amount_usd']:,.2f}) was due on
{inv['due_date']} and is now {days} day(s) past due, with ${owed:,.2f} outstanding.
If it is already on its way, please ignore this note. Otherwise you can pay in {rail_en}:

{LINK_EN}

{v['bye']}

## 한국어
{v['hi_ko']}

{inv['invoice_id']}({inv['reference']}, ${inv['amount_usd']:,.2f})의 결제 기한이 {inv['due_date']}였고,
오늘 기준 {days}일 지났어요. 남은 금액은 ${owed:,.2f}입니다.
이미 보내셨다면 이 메일은 넘겨 주세요. 아직이라면 {rail_ko}로 결제하실 수 있어요.

{LINK_KO}

{v['bye_ko']}
"""


def clarification(profile: dict, client: dict, inv: dict, got: float, diff: float, data: dict) -> str:
    v = _voice(profile, client["contact_name"])
    rail_en, rail_ko = _rail(profile)
    word, word_ko = ("short", "부족") if diff > 0 else ("over", "초과")
    return f"""# Payment clarification draft — {client['name']} · {inv['invoice_id']}

| | USD |
|---|---:|
| Billed ({inv['invoice_id']}) | {inv['amount_usd']:,.2f} |
| Received ({data.get('asset')} on {chain_name(data.get('chain', ''))}, ref {data.get('tx_ref')}) | {got:,.2f} |
| Difference ({word}) | {abs(diff):,.2f} |

## English
{v['hi']}

Thank you for your payment on {inv['invoice_id']}. We received ${got:,.2f}, while the invoice is
${inv['amount_usd']:,.2f} — {word} by ${abs(diff):,.2f}. Could this be a network or exchange fee deducted on
the way? If so, could you send the remaining ${abs(diff):,.2f} in {rail_en}? Happy to share the link:

{LINK_EN}

{v['bye']}

## 한국어
{v['hi_ko']}

{inv['invoice_id']} 결제 감사합니다. 청구 금액은 ${inv['amount_usd']:,.2f}인데 ${got:,.2f}가 들어와서
${abs(diff):,.2f}가 {word_ko}해요. 보내시는 과정에서 네트워크·거래소 수수료가 빠진 걸까요?
그렇다면 남은 ${abs(diff):,.2f}를 {rail_ko}로 보내 주실 수 있을까요?

{LINK_KO}

{v['bye_ko']}
"""


def promo_review(profile: dict, event: dict, price: float, budget: float, flags: list[str]) -> str:
    v = _voice(profile, event["from"])
    rail_en, rail_ko = _rail(profile)
    flag_lines = "\n".join(f"- {f}" for f in flags) or "- none"
    return f"""# Promotion review — {event['from']}

**Offer:** {event['subject']} — ${price} ({'prepay' if event['data'].get('prepay_required') else 'no prepay'})
**Budget:** ${budget} (this offer uses {price / budget:.0%})
**Risk flags:**
{flag_lines}
**Recommendation:** only proceed on pay-on-delivery or escrow; never prepay to a raw wallet.

## Reply draft (English)
{v['hi']}

Thanks for reaching out. I don't prepay for campaigns. If you'd like to work together, please share past
results and accept payment after delivery — I can open an escrowed payment in {rail_en} that releases
when the agreed results are confirmed.

{v['bye']}

## 답장 초안 (한국어)
{v['hi_ko']}

제안 감사합니다. 저는 캠페인 비용을 선입금하지 않아요. 함께하고 싶으시면 이전 성과 자료를 보내 주시고,
결과 확인 뒤 지급하는 방식(에스크로, {rail_ko})으로 진행할 수 있어요.

{v['bye_ko']}
"""


def decline(profile: dict, event: dict, price: float, budget: float) -> str:
    v = _voice(profile, event["from"])
    return f"""# Polite decline draft — {event['from']}

**Offer:** ${price} vs budget ${budget}

## English
{v['hi']}

Thank you for thinking of me. This is outside my current marketing budget, so I'll pass for now.
Wishing you a great campaign.

{v['bye']}

## 한국어
{v['hi_ko']}

제안 감사합니다. 지금 마케팅 예산 범위를 넘어서 이번에는 정중히 사양할게요. 좋은 캠페인 되시길 바라요.

{v['bye_ko']}
"""
