## Chapter at a glance

Number System is the base of the whole Quant paper. Almost every other chapter (HCF–LCM, simplification, averages, problems on numbers) uses the ideas below: types of numbers, divisibility, factors, unit digits and remainders.

ਸੰਖਿਆ ਪ੍ਰਣਾਲੀ (Number System) ਪੂਰੇ ਗਣਿਤ ਦੀ ਨੀਂਹ ਹੈ। ਇਸ ਅਧਿਆਇ ਵਿੱਚ ਸੰਖਿਆਵਾਂ ਦੀਆਂ ਕਿਸਮਾਂ, ਭਾਗਯੋਗਤਾ ਦੇ ਨਿਯਮ, ਗੁਣਨਖੰਡ, ਇਕਾਈ ਅੰਕ, ਬਾਕੀ (remainder) ਅਤੇ ਜੋੜ ਦੇ ਫ਼ਾਰਮੂਲੇ ਆਉਂਦੇ ਹਨ।

| Topic | What it helps you answer |
|---|---|
| Types of numbers | "Which of these is a prime / rational / co-prime pair?" |
| Place value | Forming numbers, difference of place and face value |
| Divisibility rules | Missing-digit questions, quick checks |
| Factors | Number of factors, sum of factors |
| Unit digit | Last digit of large powers and products |
| Remainders | Division algorithm, remainders of powers |
| Series sums | Sum of first n natural, odd, even numbers, squares, cubes |
| Factorials | Trailing zeros in n! |

## Types of numbers · ਸੰਖਿਆਵਾਂ ਦੀਆਂ ਕਿਸਮਾਂ

| Type | Meaning | Examples | ਪੰਜਾਬੀ |
|---|---|---|---|
| Natural | Counting numbers starting from 1 | 1, 2, 3, … | ਪ੍ਰਾਕ੍ਰਿਤਕ ਸੰਖਿਆਵਾਂ |
| Whole | Natural numbers plus 0 | 0, 1, 2, … | ਪੂਰਨ ਸੰਖਿਆਵਾਂ |
| Integer | Negative, zero and positive whole values | −3, 0, 7 | ਪੂਰਨ ਅੰਕ |
| Rational | Can be written as p/q, q ≠ 0 | 3/4, −5, 0.125, 0.333… | ਪਰਿਮੇਯ |
| Irrational | Decimal never ends and never repeats | √2, √3, π | ਅਪਰਿਮੇਯ |
| Prime | Exactly two factors: 1 and itself | 2, 3, 5, 7, 11 | ਅਭਾਜ ਸੰਖਿਆ |
| Composite | More than two factors | 4, 6, 9, 15 | ਭਾਜ ਸੰਖਿਆ |
| Co-prime pair | HCF of the two numbers is 1 | (8, 15), (14, 25) | ਸਹਿ-ਅਭਾਜ |
| Even / Odd | Divisible / not divisible by 2 | 12 / 17 | ਜਿਸਤ / ਟਾਂਕ |

> **Remember:** 1 is neither prime nor composite. 2 is the only even prime. Co-prime numbers need not be prime themselves (8 and 15 are both composite but co-prime).

**Prime test:** to check whether n is prime, divide it only by primes up to √n. Example: for 113, √113 ≈ 10.6, so test 2, 3, 5, 7. None divides 113, so 113 is prime.

There are **25 primes between 1 and 100**: 2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97.

## Face value and place value · ਅੰਕ ਦਾ ਮੁੱਲ

In 58,342 the digit 3 has **face value 3** and **place value 300** (it is in the hundreds place).

| Digit in 58,342 | Face value | Place value |
|---|---|---|
| 5 | 5 | 50,000 |
| 8 | 8 | 8,000 |
| 3 | 3 | 300 |
| 4 | 4 | 40 |
| 2 | 2 | 2 |

**Forming numbers:** with digits 0, 3, 7, 9 (each used once) the largest 4-digit number is 9730 and the smallest is 3079 (0 cannot be first).

## Divisibility rules · ਭਾਗਯੋਗਤਾ ਦੇ ਨਿਯਮ

| Divisible by | Rule | Example |
|---|---|---|
| 2 | Last digit even | 3,574 |
| 3 | Sum of digits divisible by 3 | 2,415 → 12 |
| 4 | Last two digits divisible by 4 | 7,316 → 16 |
| 5 | Last digit 0 or 5 | 8,945 |
| 6 | Divisible by both 2 and 3 | 5,412 |
| 8 | Last three digits divisible by 8 | 9,120 → 120 |
| 9 | Sum of digits divisible by 9 | 7,263 → 18 |
| 10 | Last digit 0 | 4,370 |
| 11 | (Sum of odd-place digits) − (sum of even-place digits) = 0 or a multiple of 11 | 9,163 → (9+6) − (1+3) = 11 |
| 12 | Divisible by both 3 and 4 | 7,236 |

> **Exam point:** for a composite divisor, split it into **co-prime** parts. Divisible by 12 means divisible by 3 and 4 (not 2 and 6, because 2 and 6 are not co-prime).

**Missing digit example:** find the smallest digit * so that 47*2 is divisible by 9. Digit sum = 4 + 7 + * + 2 = 13 + *. The next multiple of 9 is 18, so * = 5.

## Factors · ਗੁਣਨਖੰਡ

Write the number as a product of primes: N = a^p × b^q × c^r.

| Quantity | Formula | Example: 72 = 2³ × 3² |
|---|---|---|
| Number of factors | (p+1)(q+1)(r+1) | (3+1)(2+1) = 12 |
| Sum of factors | [(a^(p+1) − 1)/(a − 1)] × [(b^(q+1) − 1)/(b − 1)] | (15)(13) = 195 |
| Number of odd factors | Ignore the power of 2 | (2+1) = 3 → 1, 3, 9 |

> **Remember:** only **perfect squares** have an odd number of factors (36 has 9 factors). This is a common one-line question.

## Unit digit of powers · ਇਕਾਈ ਅੰਕ

The last digit of powers repeats in a cycle of at most 4.

| Last digit | Cycle | Cycle length |
|---|---|---|
| 0, 1, 5, 6 | Same digit always | 1 |
| 4 | 4, 6 | 2 |
| 9 | 9, 1 | 2 |
| 2 | 2, 4, 8, 6 | 4 |
| 3 | 3, 9, 7, 1 | 4 |
| 7 | 7, 9, 3, 1 | 4 |
| 8 | 8, 4, 2, 6 | 4 |

**Method:** divide the power by 4 and use the remainder (remainder 0 means take the 4th term).

*Example:* unit digit of 7^83. 83 ÷ 4 leaves 3, so take the 3rd term of 7, 9, 3, 1 → **3**.

*Example:* unit digit of 23 × 47 × 59 = unit digit of 3 × 7 × 9 = 189 → **9**.

## Remainders · ਬਾਕੀ

**Division algorithm:** Dividend = Divisor × Quotient + Remainder, with 0 ≤ remainder < divisor.

| Rule | Example |
|---|---|
| Remainder of a sum = sum of remainders (then reduce) | (47 + 38) ÷ 5 → 2 + 3 = 5 → 0 |
| Remainder of a product = product of remainders (then reduce) | (17 × 23) ÷ 5 → 2 × 3 = 6 → 1 |
| If a ÷ d leaves 1, then a^n ÷ d leaves 1 | 9^50 ÷ 8 → 9 leaves 1 → 1 |
| If a ÷ d leaves d − 1 (i.e. −1), a^n leaves 1 for even n and d − 1 for odd n | 8^25 ÷ 9 → (−1)^25 → 8 |
| (x^n − a^n) is always divisible by (x − a) | 7^10 − 3^10 is divisible by 4 |
| (x^n + a^n) is divisible by (x + a) when n is odd | 5^9 + 2^9 is divisible by 7 |

*Example:* a number leaves remainder 7 when divided by 12. What is the remainder when it is divided by 4? Since 12 is a multiple of 4, divide 7 by 4 → **3**.

## Useful sums · ਜੋੜ ਦੇ ਫ਼ਾਰਮੂਲੇ

| Sum | Formula | Check (n = 10) |
|---|---|---|
| 1 + 2 + … + n | n(n+1)/2 | 55 |
| First n odd numbers | n² | 100 |
| First n even numbers | n(n+1) | 110 |
| 1² + 2² + … + n² | n(n+1)(2n+1)/6 | 385 |
| 1³ + 2³ + … + n³ | [n(n+1)/2]² | 3025 |

**Arithmetic progression (AP):** a, a+d, a+2d, …

- nth term: Tₙ = a + (n−1)d
- Sum of n terms: Sₙ = n/2 × (first + last)
- Number of terms: (last − first)/d + 1

*Example:* how many 2-digit numbers are divisible by 7? First 14, last 98, so (98 − 14)/7 + 1 = **13**.

## Trailing zeros in n! · ਅੰਤ ਵਾਲੀਆਂ ਸਿਫ਼ਰਾਂ

Each zero needs a pair of 2 and 5. There are always more 2s, so count the 5s:

zeros in n! = ⌊n/5⌋ + ⌊n/25⌋ + ⌊n/125⌋ + …

*Example:* 100! → 20 + 4 = **24** zeros. 250! → 50 + 10 + 2 = **62** zeros.

## Fast identities · ਫ਼ਾਰਮੂਲੇ

| Identity | Quick use |
|---|---|
| (a + b)² = a² + 2ab + b² | 103² = 10000 + 600 + 9 = 10609 |
| (a − b)² = a² − 2ab + b² | 98² = 10000 − 400 + 4 = 9604 |
| a² − b² = (a + b)(a − b) | 57² − 43² = 100 × 14 = 1400 |
| a³ + b³ = (a + b)(a² − ab + b²) | Simplifying fraction sums |
| a³ − b³ = (a − b)(a² + ab + b²) | Simplifying fraction differences |
| If a + b + c = 0, then a³ + b³ + c³ = 3abc | Shortcut for cube sums |

## Worked examples

**1. Number of factors.** How many factors does 360 have?
360 = 2³ × 3² × 5¹ → (3+1)(2+1)(1+1) = **24**.

**2. Least number to add.** What least number must be added to 1,000 to make it divisible by 17?
1000 = 17 × 58 + 14. Add 17 − 14 = **3**.

**3. Greatest number to subtract.** What least number must be subtracted from 2,000 to make it divisible by 23?
2000 = 23 × 86 + 22. Subtract **22**.

**4. Sum of consecutive numbers.** The sum of three consecutive even numbers is 126. Find the largest.
Middle = 126 ÷ 3 = 42, so the numbers are 40, 42, 44 → **44**.

**5. Unit digit of a sum.** Unit digit of 2^41 + 3^42.
41 ÷ 4 leaves 1 → 2; 42 ÷ 4 leaves 2 → 9. Sum 2 + 9 = 11 → **1**.

## Common traps

1. Counting 1 as a prime number.
2. Using 2 and 6 (not co-prime) to test divisibility by 12.
3. Taking remainder 0 in the unit-digit cycle as the 1st term instead of the 4th.
4. Forgetting ⌊n/25⌋ when counting trailing zeros.
5. Putting 0 as the first digit when forming the smallest number.

## Quick revision

- Natural ⊂ Whole ⊂ Integer ⊂ Rational; √2, π are irrational.
- 1 is neither prime nor composite; 2 is the only even prime; 25 primes below 100.
- Number of factors of a^p b^q = (p+1)(q+1); perfect squares have an odd count.
- Unit-digit cycles: 2, 3, 7, 8 repeat every 4; 4 and 9 every 2; 0, 1, 5, 6 never change.
- Sum 1 to n = n(n+1)/2; first n odd = n²; trailing zeros = count of 5s.

Test yourself on this chapter with the [Number System MCQs](/category-quant-01-number-system). Next: [HCF and LCM](/material-maths-hcf-and-lcm-notes-punjabi-english).
