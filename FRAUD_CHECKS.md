# How someone could cheat, and what stops them

Each guard has a test in `tests/`.

## Vendors

| The cheat | What stops it |
|---|---|
| Inflate a line amount while quantity and price look right | Quantity × price must equal the amount |
| Overcharge a little on every part delivery | The overcharge itself is measured, not only the PO total |
| Bill a similar but wrong item | A name that is only similar must be confirmed by a person |
| Overbill one item while the total still fits | Quantities are tracked per item, across all invoices |
| Bill for goods that never arrived | Billed quantities can't pass what was delivered, unless the PO allows an advance |
| Take an advance, then bill the full amount | Advances must be taken off |
| Re-send a bill with a small change to its number | Look-alike characters, spacing and added endings are seen through |
| Send an invoice that belongs to another company | The name and tax ID it is billed to must be ours |
| Send a blurry photo, so a figure is misread | Sharpness is measured. An unclear picture is never approved as it is |
| Ask for a different currency | It must be the PO's currency |

## Strangers

| The scam | What stops it |
|---|---|
| Copy a vendor's invoice and send it from another address | The sender must be on the vendor's record, and the email provider must have verified it |
| Write from any Gmail address when the vendor uses Gmail | The whole address must match |
| "Our bank details changed", a UPI ID, a QR code or a link | Held and quoted. Payment only goes to the account on record |
| Print your own phone number | The app shows the number from our records |
| Send a fake copy first, so the real invoice is rejected | A suspicious invoice is held. It never causes the real one to be rejected |
| Hide text in the PDF that only the AI can see | The AI gets pictures of the pages |
| Print instructions for the AI on the page | It only reads fields, and rules decide. The message is held as possible fraud |
| Guess passwords, use a bad website, upload a giant page, hide code in an invoice | Slowed guesses, same-site requests only, size limits, and all text shown as plain text |

## Honest mistakes by staff

| The mistake | What helps |
|---|---|
| Rejecting or approving the wrong invoice | Undo the decision, with a reason, until it is on a payment list or its order is complete |
| Recording the wrong delivery | Remove it, with a reason |
| Changing figures to get an invoice through | Whoever corrects the AI reading can't approve it, and the picture never changes |
| Approving after something changed | Every check runs again first |

## What it can't stop

- **A fake that copies everything correctly.** The app would approve it, but payment still goes only to the vendor's account on record, for goods we ordered and recorded as delivered.
- **A dishonest employee.** One person can approve, so a bad approval is found afterwards, by name. The people who approve can't create orders or record deliveries, and changing a vendor's bank account takes two of them. The Admin account can change records, so a real company would switch it off.
- **A vendor whose own mailbox was hacked.** Only the bank account check and a phone call help.
- **A wrong PO or a false delivery record.** The app trusts both.
- **Someone with access to the server**, who could rebuild the log.
