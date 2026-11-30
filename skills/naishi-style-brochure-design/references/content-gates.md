# Content, evidence and privacy gates

A brand brochure is sent outside the company. Everything on it must be true, attributable and
safe to forward. Read this file completely before collecting material.

## Evidence ledger

- Keep a ledger (in the manifest's Sources section) with one row per claim: the page, the
  claim, the source (profile file, website page and capture date, poster, transcript,
  article) and the date it was true.
- Every content page has a footer naming its source and date, for example
  「数据来源：官网首页，2026-11-10；读者数为运营口径」.
- Numbers keep the source's own caliber. When two sources disagree, use the newer confirmed
  one and note the other in the ledger.
- Absolute dates only. Do not describe a plan as a fact; a poster lineup is an invitation,
  not proof that someone spoke.
- Speaker notes follow the same rules as slides; they are inside the PPTX that gets forwarded.

## People

- Mentors, advisors, partners and guests appear only with names, titles and photos from
  their latest confirmed source. Check every archive that lists them (each event's poster,
  not only one), because rosters change between editions.
- When a person sends a preferred introduction, use it word for word except for the deck's
  standard spacing between Chinese and Latin text, and drop older titles that conflict with it.
- If two archive records might be the same person, do not merge or split them on a guess;
  write the question on the open-items list.
- Before the deck goes out, every person shown confirms their name, title and photo. Keep
  this on the open-items list until they do.

## Photos and video

- Prefer the brand's own event photos. Third-party photos only appear small and captioned,
  never as backgrounds or decoration.
- Avoid frontal close-ups of students or attendees who did not agree to promotion.
- Crop out anything carrying someone else's contact details, such as a personal QR code on
  an exhibition board.
- Portrait crops keep faces undistorted; match the image box to the frame instead of stretching.
- Client project videos and other work made for clients stay out unless the client agreed.

## Contact details

- Use only the official website and public QR codes from the brand profile. No personal
  phone numbers, email addresses or messaging IDs, including in notes.
- Never print a QR payload in the deck, notes, manifest or chat; `qr_check.swift` prints
  only the scheme, host and length.
- Every page with a QR code carries `data-qr` and must decode to the source file in the gates.

## Internal and third-party information

- Revenue, costs, settlement details, valuations, fundraising, paid-user counts and other
  internal numbers stay out unless the user explicitly approves them for this audience.
- Client and partner names appear only when their public use is confirmed; a speaking venue
  is not automatically a client.
- Documents marked internal, other organisations' staff names and contact data, and private
  chat content never feed the deck.
- Keep a deny list of internal names outside the deck folder (`gates.denyFile`). A sweep hit
  passes only after a person reviews it and records it in `gates.acceptedHits` with the reason
  in the manifest.

## Logo and brand assets

- Every page shows the brand's official logo, chosen for the background (light logo on dark
  pages, dark logo on light pages), at its own proportions with clear space.
- Use the brand's original logo files; never redraw, generate or replace the logo with text.
- Partner logos come from the partners' own published files.

## Reference material

The reference brochure lends layout and visual language only: none of its wording, numbers,
pictures, logo or mascot goes into a brochure made with this Skill. See
[naishi-style.md](naishi-style.md) for what is and is not taken.
