# The message map: families, lifecycle, schemes

MXscope validates eleven message definitions, but the definitions are
not the point on their own. A payment is a *conversation* between
parties who never share a system: a customer instructs a bank, banks
settle with each other, correspondents fund the leg they cannot settle
directly, everyone reports status back, and the account holder reads
the result on a statement. Each ISO 20022 family owns one leg of that
conversation.

## Families: who sends what to whom

| Family | Stands for | Conversation | MXscope supports |
|---|---|---|---|
| **pain** | **Pa**yments **In**itiation | Customer ↔ their bank: "make this payment", "collect this under my mandate", "here is what happened to it" | `pain.001` credit-transfer initiation, `pain.008` direct-debit initiation, `pain.002` status report |
| **pacs** | **Pa**yments **C**learing & **S**ettlement | Bank ↔ bank (directly, via a CSM, or via correspondents): the interbank leg, its status, its return | `pacs.008` customer credit transfer, `pacs.009` FI credit transfer / cover, `pacs.002` status report, `pacs.004` payment return, `pacs.028` status request |
| **camt** | **Ca**sh **M**anagemen**t** | Bank → account holder: "here is your account" | `camt.052` interim report, `camt.053` statement, `camt.054` debit/credit notification |

The same business event therefore appears in several messages wearing
different clothes. The customer's instruction (`pain.001`) becomes the
debtor bank's interbank instruction (`pacs.008`); if the debtor bank
has no account relationship with the creditor bank, a correspondent
leg funds it (`pacs.009` COV — the cover carries the underlying
customer details precisely so the creditor bank can screen and credit
the right person); status flows back at both levels (`pacs.002`
bank-to-bank, `pain.002` bank-to-customer); the creditor sees a
notification (`camt.054`) and later a statement line (`camt.053`).

## Lifecycle of one credit transfer

```mermaid
sequenceDiagram
    participant C as Customer (debtor)
    participant DB as Debtor bank
    participant CSM as Clearing / correspondent
    participant CB as Creditor bank
    participant B as Beneficiary (creditor)
    C->>DB: pain.001 CustomerCreditTransferInitiation
    DB-->>C: pain.002 CustomerPaymentStatusReport (ACCP / RJCT + reason)
    DB->>CSM: pacs.008 FIToFICustomerCreditTransfer
    opt no direct account relationship
        DB->>CSM: pacs.009 COV cover (funds the pacs.008 leg)
    end
    CSM->>CB: pacs.008 (settlement)
    CB-->>DB: pacs.002 FIToFIPaymentStatusReport (ACSC / RJCT + reason)
    DB-->>C: pain.002 final status
    CB-->>B: camt.054 debit/credit notification
    CB-->>B: camt.053 account statement (OPBD + entries = CLBD)
    opt creditor account closed / cannot credit
        CB->>DB: pacs.004 payment return (reason AC04, amount minus charges)
    end
    opt status unknown
        DB->>CB: pacs.028 payment status request
        CB-->>DB: pacs.002 status report (the answer)
    end
```

References are what stitch the conversation together, which is why so
many rules are about them: `MsgId` identifies a message,
`OrgnlMsgId`/`OrgnlMsgNmId` point a status report at its original,
`EndToEndId`/`OrgnlEndToEndId` follow one transaction from initiation
to statement, and the `UETR` tracks the cross-border leg end to end
(SWIFT gpi).

## Supported messages

| Message | Version | Business purpose | Typical sender → receiver |
|---|---|---|---|
| CustomerCreditTransferInitiation | `pain.001.001.09` | Customer instructs credit transfers | Corporate/customer → debtor bank |
| CustomerPaymentStatusReport | `pain.002.001.10` | Bank reports acceptance/rejection of the initiation | Debtor bank → customer |
| FIToFIPaymentStatusReport | `pacs.002.001.10` | Interbank status of a pacs.008/pacs.009 | Creditor/CSM bank → debtor bank |
| FIToFICustomerCreditTransfer | `pacs.008.001.08` | Interbank leg of a customer payment | Debtor bank → creditor bank / CSM |
| FIToFIFinInstnCdtTrf | `pacs.009.001.08` | Bank-to-bank transfer; **COV** variant covers an underlying customer payment | Debtor bank → correspondent / creditor bank |
| CustomerDirectDebitInitiation | `pain.008.001.08` | Creditor collects under a signed mandate | Creditor → creditor bank |
| PaymentReturn | `pacs.004.001.10` | Settled payment sent back, with return reason | Creditor/CSM bank → debtor bank |
| FIToFIPaymentStatusRequest | `pacs.028.001.03` | Asking after a payment; answer is a pacs.002 | Debtor bank → creditor/CSM bank |
| BankToCustomerAccountReport | `camt.052.001.08` | Intraday interim report (ITBD/ITAV balances) | Account-servicing bank → account holder |
| BankToCustomerStatement | `camt.053.001.08` | Periodic account statement with balances and entries | Account-servicing bank → account holder |
| BankToCustomerDebitCreditNotification | `camt.054.001.08` | Intraday advice that money moved | Account-servicing bank → account holder |

The `pacs.009` variant is detected and reported: `UndrlygCstmrCdtTrf`
present means **COV** (cover — underlying debtor/creditor names are
then mandatory, MXV030); absent means **core** (a bank's own money
moving, e.g. liquidity or nostro funding — legitimate, so it is
reported as a variant, not flagged as a finding).

## Same message, different rulebook: scheme profiles

A message *definition* says what fields exist. A *scheme* (SEPA SCT,
SEPA Instant, SWIFT gpi cross-border…) says which values are allowed,
what is mandatory, and what happens next. The same `pacs.008` is a
different payment in Frankfurt-to-Amsterdam SEPA traffic than in a
correspondent chain to Singapore:

| Dimension | SEPA SCT | SEPA Instant (SCT Inst) | Cross-border (gpi) | Generic |
|---|---|---|---|---|
| Currency | EUR only | EUR only | Any (FX leg possible) | Any |
| Charges (`ChrgBr`) | `SLEV` | `SLEV` | `DEBT`/`CRED`/`SHAR`, never `SLEV` | Any valid code |
| Account identification | IBAN | IBAN | IBAN or other, agents by BIC | Any |
| Declared how | `SvcLvl/Cd = SEPA` | `LclInstrm/Cd = INST` | UETR + agent BICs | — |
| Timing | Batch cycles, D+1 | Seconds, 24/7/365 | Correspondent chain, gpi tracking | — |
| MXscope rules | MXV039–MXV042, MXV050 | MXV039–MXV041, MXV043, MXV050 | MXV044–MXV046, MXV050, MXV052–MXV053 | Base catalogue |

MXscope models this as **profile overlays** on one catalogue
([ADR 0004](adr/0004-scheme-profiles-as-rulebook-overlays.md)):
`--profile {auto,generic,sepa,sepa-instant,cross-border}`, default
`auto`. Auto-detection heuristics, in order:

1. `LclInstrm/Cd` or `SvcLvl/Cd` = `INST` → **sepa-instant**
   (checked first: SCT Inst messages often also declare `SEPA`)
2. `SvcLvl/Cd` = `SEPA` → **sepa**
3. `pacs.008` with a UETR and (non-EUR amount or `DEBT`/`SHAR`/`CRED`
   charges) → **cross-border**
4. otherwise → **generic**

The applied profile (and whether it was auto-detected or explicit) is
always in the output, text and JSON. An explicit `--profile` overrides
detection — useful when a channel implies the scheme by context
instead of declaring it in the message.

### Worked example: one pacs.008, three verdicts

`samples/valid-pacs008.xml` (single transaction — CBPR+ is one per
message; EUR, `ChrgBr` SHAR, UETR, IBAN accounts, agent BICs):

```bash
$ mxscope samples/valid-pacs008.xml            # auto → cross-border
samples/valid-pacs008.xml: VALID (pacs.008.001.08)
  Profile: cross-border (auto-detected)
  Validated against: ISO 20022 pacs.008.001.08 · SWIFT CBPR+ (swift.cbprplus.03) · ...

$ mxscope --profile generic samples/valid-pacs008.xml
samples/valid-pacs008.xml: VALID (pacs.008.001.08)
  Profile: generic (explicit)
  Validated against: ISO 20022 pacs.008.001.08 · no scheme rulebook (generic profile) · ...

$ mxscope --profile sepa samples/valid-pacs008.xml
samples/valid-pacs008.xml: INVALID (pacs.008.001.08)
  Profile: sepa (explicit)
  Validated against: ISO 20022 pacs.008.001.08 · EPC 2025 SCT Rulebook v1.2 · ...
  ERRORS (1):
    [MXV040 · epc-sct-2025-v1.2] .../CdtTrfTxInf/ChrgBr
      ChrgBr SHAR under the sepa profile; SEPA charges must be SLEV.
  WARNINGS (1):
    [MXV042 · epc-sct-2025-v1.2] /Document
      No SvcLvl/Cd = SEPA declared under the sepa profile.
```

Nothing about the XML changed. The *rulebook* did, and the output now
names its version — which is exactly how scheme validation works in
production, and why "is this message
valid?" is always an incomplete question without "for which scheme?".

## Channels and usage guidelines (honest framing)

Scheme is not the only overlay. The same `pain.001` arriving through a
corporate channel (host-to-host file, EBICS, a bank's web-service/API
channel, an ERP connector) is usually governed by that channel's
*usage guidelines*: which optional elements the bank actually accepts,
character sets, file-level vs message-level batching, cut-off times,
signing/encryption envelopes around the XML. Two banks can both claim
"SEPA pain.001" and accept materially different subsets.

MXscope deliberately does **not** invent channel rules: there is no
public, citable rulebook for "the WS channel" the way the EPC SEPA
rulebooks and SWIFT gpi rules exist, and guessing at one would be
exactly the kind of false precision this tool avoids. What it does
instead:

- profile overlays encode the scheme rules that *are* public and
  stable (currency, charges, IBAN, instant declaration, UETR/BIC);
- warnings (not errors) where channels legitimately differ — e.g.
  MXV042, because some channels imply SEPA by context;
- the profile mechanism itself is the extension point: a channel
  rulebook, when one is documented, becomes another overlay, not a
  fork of the catalogue.

Direct debits run the conversation in reverse: the creditor initiates
(`pain.008`) under a mandate the debtor signed, which is why mandate
reference, signature date, creditor identifier and sequence type
(FRST/RCUR/FNAL/OOFF) are first-class rules (MXV058–MXV062) rather
than decoration. A `pacs.004` return is not a rejection: the payment
settled, then came back — reason code and returned-vs-original amount
are the checks that matter (MXV054–MXV057). Note the EPC interbank
return version is `pacs.004.001.09`; MXscope supports the CBPR+
`pacs.004.001.10`, so SEPA-profile verdicts on returns are indicative.

## Roadmap

`camt.056` cancellation requests / `camt.029` resolution and
`head.001` business application header are the remaining guide
messages. Additional versions per type and official XSD validation
remain future work (see README roadmap).
