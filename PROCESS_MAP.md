# Process map

```mermaid
flowchart TD
  A[Invoice arrives by email or upload] --> B{Can the file be opened?}
  B -- No --> H[On hold: ask for a new copy]
  B -- Yes --> C[AI reads every document in the file]
  C -- AI is busy --> C2[Waits, then tries again by itself] --> C
  C --> S{Is the picture clear, and do both AI readings agree?}
  S -- No --> B2[On hold: ask for a clear copy, or a person checks every figure and someone else approves]
  S -- Yes --> D[Rules run 7 checks]
  D --> E{First problem found?}
  E -- Possible fraud --> F[A person calls the vendor on the number we have on record]
  E -- Wrong price, quantity, sums, date or tax --> G[Ask the vendor to correct it, or correct what the AI read]
  E -- Seen before --> I[Compare the two and reject the duplicate]
  E -- No PO number --> J[A person confirms the order]
  E -- Not delivered yet --> K[Waits. Checked again when goods are recorded]
  E -- None --> L{Within the automatic limit, and nothing for a person?}
  L -- Yes --> M[The app approves it]
  L -- No --> N[Asha or Meera approves it]
  M --> O[Payment list: money goes only to the account on record]
  N --> O
```

## The 7 checks, in order

1. **File.** It opens and has 20 pages or fewer. An exact copy of a file we have is never added twice.
2. **AI reading.** Every document in the file is read. The AI sees only the picture and never the rules. The app measures how sharp each photo or scan is. A blurry, faint or tiny one is held, even if the AI says it could read it. A clear photo or scan is read a second time, by another AI model when it is available, without being told what the first reading was. Any difference is held, and without a second model a person approves. In a normal PDF, the invoice number, total, bank account, tax IDs, PO number and company billed must also be in the file’s own text, or the reading isn’t trusted.
3. **Totals and dates.** The company it is billed to is ours, by name and tax ID, and our name is printed in the file itself. Nothing is missing, it isn't dated in the future, and lines, tax and total add up. The only difference allowed is the one in Settings (₹1), or the smallest coin per line.
4. **Vendor.** The vendor is on our list and not blocked. The sender, tax ID and bank account match our record, and no message tries to steer the app.
5. **Duplicates.** No older invoice from this vendor has the same number, or the same date and total on the same order.
6. **Order.** The order is open and belongs to this vendor. Item, price, quantity, currency and tax fit, counting everything billed before.
7. **Delivery.** What is billed has arrived, unless the order allows paying first.

## What always needs a person

- Any failed check, any picture that isn’t clear, and any amount over the limit (₹1,00,000 at the start)
- Invoices to be paid before delivery
- AI readings someone checked or corrected (a different person approves), orders someone matched by hand, and decisions someone undid
- Suspected fraud that a phone call cleared
- Uploads that don't say who sent them, discounts, and advances taken off

## What can never happen

- Text on an invoice or in an email changes a rule, a price or a bank account
- One person changes a vendor's bank account alone
- An invoice goes on two payment lists, or is changed after it is on one
- An invoice whose sums don't add up, or whose picture isn't clear, is approved as it is
- A check that found a problem is shown as passed

## Assumptions

- Every invoice belongs to one purchase order. One order can have many items and many invoices.
- Money is never converted between currencies.
- Invoices are checked against what was agreed on the order, not against each country's tax law.
- Accounts payable owns every item on hold. Meera owns the rules.
