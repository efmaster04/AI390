Formula form assumed (linear context growth per step, quadratic total); check against the Module 4 slide before citing.

Untrimmed tokens and savings: derived, not measured. Scale each reported input by full/trimmed prompt characters. S is the measured first input of each turn; Δ is the mean consecutive change in derived untrimmed inputs (zero for one step). Model = n·S + Δ·n(n−1)/2. Difference = 100 × (model − measured) / measured. A task sums its turn predictions. Modeled USD retains observed output usage. The growth estimate is fitted to each turn. Scripted counts are fixtures and missing usage stays null.

| Task | Token source | Steps | Reported input | Model input | Difference (%) | Saved tokens (derived) | List USD | Modeled USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| W4-T01 | provider usage | 2 | 3227 | 3227 | 0 | 0 | 0.00098525 | 0.00098525 |
| W4-T02 | provider usage | 3 | 6343 | 6004.5 | -5.3365915 | 0 | 0.00189175 | 0.001807125 |
| W4-T03 | provider usage | 2 | 3327 | 3327 | 0 | 0 | 0.00105975 | 0.00105975 |
| W4-T04 | provider usage | 2 | 3242 | 3242 | 0 | 0 | 0.0010145 | 0.0010145 |
| W4-T05 | provider usage | 4 | 7289 | 7289 | 0 | 0 | 0.00227075 | 0.00227075 |
| W4-T06 | provider usage | 3 | 5460 | 5460 | 0 | 0 | 0.001803 | 0.001803 |
| W4-T07 | provider usage | 5 | 9116 | 9116 | 0 | 0 | 0.0028355 | 0.0028355 |
| W4-T08 | provider usage | 2 | 3362 | 3362 | 0 | 0 | 0.0010835 | 0.0010835 |
| W4-T09 | provider usage | 1 | 1560 | 1560 | 0 | 0 | 0.0004875 | 0.0004875 |
| W4-T10 | provider usage | 1 | 1557 | 1557 | 0 | 0 | 0.00046425 | 0.00046425 |
| W4-T11 | provider usage | 2 | 4655 | 4881.1583 | 4.8583951 | 226.15829 | 0.00128675 | 0.0013432896 |
| W4-T12 | provider usage | 4 | 7729 | 7729 | 0 | 0 | 0.00245425 | 0.00245425 |
| W4-T13 | provider usage | 1 | 1567 | 1567 | 0 | 0 | 0.00047125 | 0.00047125 |
| W4-T14 | provider usage | 3 | 5098 | 5082 | -0.31384857 | 0 | 0.0014665 | 0.0014625 |
| W4-T15 | provider usage | 3 | 5737 | 6111 | 6.5190866 | 0 | 0.00183925 | 0.00193275 |
| W4-T16 | provider usage | 3 | 5001 | 5001 | 0 | 0 | 0.00151725 | 0.00151725 |
| W4-T17 | provider usage | 3 | 5661 | 5661 | 0 | 0 | 0.00181125 | 0.00181125 |
| W4-T18 | provider usage | 3 | 5822 | 6157.5 | 5.7626245 | 0 | 0.001673 | 0.001756875 |
