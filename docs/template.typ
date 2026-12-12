// Shared page/heading styling for the BlueDrop manual.
#let manual(title: "", subtitle: "", authors: (), body) = {
  set document(title: title, author: authors)
  set page(
    paper: "us-letter",
    margin: (x: 1in, y: 1in),
    numbering: "1",
    header: context {
      if counter(page).get().first() > 1 [
        #set text(size: 9pt, fill: luma(100))
        #title #h(1fr) #subtitle
      ]
    },
  )
  set text(font: ("Libertinus Serif", "New Computer Modern"), size: 11pt)
  set par(justify: true)
  show table: set par(justify: false)
  set heading(numbering: "1.1")
  set math.equation(numbering: "(1)")
  show raw.where(block: true): block.with(
    fill: luma(245), inset: 8pt, radius: 3pt, width: 100%,
  )
  show link: set text(fill: rgb("#1f4e9c"))

  // Title page
  align(center + horizon)[
    #text(size: 24pt, weight: "bold")[#title] \
    #v(0.5em)
    #text(size: 14pt)[#subtitle] \
    #v(2em)
    #authors.join(", ") \
    #datetime.today().display("[month repr:long] [day], [year]")
  ]
  pagebreak()
  outline(depth: 2)
  pagebreak()

  body
}

// Callout for notes/warnings in the text.
#let note(body, kind: "Note") = block(
  fill: rgb("#eef3fb"), stroke: (left: 3pt + rgb("#1f4e9c")),
  inset: 8pt, width: 100%,
)[*#kind:* #body]

// Inline reference to a library function, e.g. #fn("calc_drag_force").
#let fn(name) = raw(name + "()")
