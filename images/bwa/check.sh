work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
read1=TCAGTAAGACTGTCCCGTGGCGTAGGTCATAACGTCACTACTTCAGGTCG
printf '>target\nCCGAT%sGTAA\n' "$read1" > ref.fa
printf '>read\n%s\n' "$read1" > read.fa
bwa index ref.fa
bwa mem ref.fa read.fa > aligned.sam
grep -q "$(printf '^read\t0\ttarget\t6\t[0-9]*\t50M\t')" aligned.sam
