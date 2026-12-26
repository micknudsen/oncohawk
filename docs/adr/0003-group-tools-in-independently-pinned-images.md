# Group related tools in independently pinned container images

Oncohawk versions and pins each group of related tools independently because
changing an image invalidates every gwflow Task that uses it. Grouping tools
that change together keeps unrelated work reusable while limiting the number
of images to build and test. Each image may contain multiple independently
locked Conda environments.
