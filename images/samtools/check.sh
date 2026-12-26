work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
printf '>target\nATCGTACG\n' > ref.fa
samtools faidx ref.fa
grep -q "$(printf '^target\t8\t')" ref.fa.fai
{
    printf '@SQ\tSN:target\tLN:8\n'
    for pair in a b; do
        printf '%s\t99\ttarget\t1\t60\t4M\t=\t5\t8\tATCG\tIIII\n' "$pair"
        printf '%s\t147\ttarget\t5\t60\t4M\t=\t1\t-8\tTACG\tIIII\n' "$pair"
    done
} > pairs.sam
samtools fixmate -m pairs.sam pairs.bam
samtools sort -o sorted.bam pairs.bam
samtools markdup sorted.bam marked.bam
samtools index marked.bam
test "$(samtools view -c -f DUP marked.bam target)" = 2
test "$(samtools depth -r target:3-3 marked.bam)" = "$(printf 'target\t3\t1')"
