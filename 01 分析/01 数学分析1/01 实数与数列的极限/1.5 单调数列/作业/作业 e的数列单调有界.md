---
type: 作业
id:
order: 10
name: e的数列单调有界
aliases: []
summary: $(1+1/n)^n$ 单调递增且有上界
intuition:
depends_on: ["[[定理 单调收敛定理]]"]
source: 自编（示例条目）
status: 待审
errata: []
hw_status: 未做
tags: []
---

> [!exercise] 作业（e的数列单调有界）
> 设 $a_n=\left(1+\dfrac{1}{n}\right)^n$。证明 $\{a_n\}$ 单调递增且有上界，从而收敛。

## 我的解答



> [!solution]- 参考解答与批改
> **单调递增。** 对 $n+1$ 个正数 $1,\ 1+\frac{1}{n},\ \dots,\ 1+\frac{1}{n}$（后 $n$ 个相同）用算术–几何平均不等式：
> $$
> \sqrt[n+1]{\left(1+\frac{1}{n}\right)^n}<\frac{1+n\left(1+\frac{1}{n}\right)}{n+1}=1+\frac{1}{n+1} ,
> $$
> 等号不成立是因为这 $n+1$ 个数不全相等。两边取 $n+1$ 次方得 $a_n<a_{n+1}$。
>
> **有上界。** 由二项式定理，
> $$
> \begin{aligned}
> a_n&=\sum_{k=0}^{n}\binom{n}{k}\frac{1}{n^k}=\sum_{k=0}^{n}\frac{1}{k!}\prod_{j=0}^{k-1}\left(1-\frac{j}{n}\right)\le\sum_{k=0}^{n}\frac{1}{k!}\\
> &\le 1+1+\frac{1}{2}+\frac{1}{2^2}+\cdots+\frac{1}{2^{n-1}}<3 ,
> \end{aligned}
> $$
> 其中用到 $k!\ge 2^{k-1}$（$k\ge 1$）。
>
> 由[[定理 单调收敛定理|单调收敛定理]]，$\{a_n\}$ 收敛，它的极限记作 $\mathrm{e}$。
