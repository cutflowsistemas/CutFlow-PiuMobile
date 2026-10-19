//! Matriz simétrica em perfil (skyline) com Cholesky que pula pivôs nulos, e ordenação RCM.
//! Esboços são quase sempre cadeias (contornos), então o perfil fica estreito e o custo ~ linear.

#[derive(Clone)]
pub struct Sky {
    pub first: Vec<usize>,
    off: Vec<usize>,
    pub a: Vec<f64>,
    pub skip: Vec<bool>,
}

impl Sky {
    pub fn new(first: Vec<usize>) -> Sky {
        let mut off = Vec::with_capacity(first.len());
        let mut t = 0;
        for (i, &f) in first.iter().enumerate() {
            off.push(t);
            t += i - f + 1;
        }
        let n = first.len();
        Sky { first, off, a: vec![0.0; t], skip: vec![false; n] }
    }
    pub fn n(&self) -> usize {
        self.first.len()
    }
    #[inline]
    fn at(&self, i: usize, j: usize) -> usize {
        self.off[i] + j - self.first[i]
    }
    /// soma em (i, j), i >= j
    #[inline]
    pub fn add(&mut self, i: usize, j: usize, v: f64) {
        let k = self.at(i, j);
        self.a[k] += v;
    }
    pub fn diag(&self, i: usize) -> f64 {
        self.a[self.at(i, i)]
    }
    pub fn add_diag(&mut self, v: f64) {
        for i in 0..self.n() {
            self.add(i, i, v);
        }
    }
    /// Cholesky L·Lᵀ in place. Pivô <= rtol·diag original vira "pulado" (coluna dependente).
    pub fn chol(&mut self, rtol: f64) {
        let n = self.n();
        for i in 0..n {
            let (fi, oi) = (self.first[i], self.off[i]);
            let d0 = self.a[oi + i - fi];
            for j in fi..i {
                let ij = oi + j - fi;
                if self.skip[j] {
                    self.a[ij] = 0.0;
                    continue;
                }
                let (fj, oj) = (self.first[j], self.off[j]);
                let k0 = fi.max(fj);
                let mut s = self.a[ij];
                for k in k0..j {
                    s -= self.a[oi + k - fi] * self.a[oj + k - fj];
                }
                self.a[ij] = s / self.a[oj + j - fj];
            }
            let mut d = d0;
            for k in fi..i {
                let l = self.a[oi + k - fi];
                d -= l * l;
            }
            if d <= rtol * d0 || d <= 1e-300 {
                self.skip[i] = true;
                self.a[oi + i - fi] = 1.0;
            } else {
                self.a[oi + i - fi] = d.sqrt();
            }
        }
    }
    /// Resolve L·Lᵀ x = b depois de `chol`; pivôs pulados dão 0.
    pub fn solve(&self, b: &mut [f64]) {
        let n = self.n();
        for i in 0..n {
            let (fi, oi) = (self.first[i], self.off[i]);
            if self.skip[i] {
                b[i] = 0.0;
                continue;
            }
            let mut s = b[i];
            for k in fi..i {
                s -= self.a[oi + k - fi] * b[k];
            }
            b[i] = s / self.a[oi + i - fi];
        }
        for i in (0..n).rev() {
            let (fi, oi) = (self.first[i], self.off[i]);
            if self.skip[i] {
                b[i] = 0.0;
                continue;
            }
            b[i] /= self.a[oi + i - fi];
            let xi = b[i];
            for k in fi..i {
                b[k] -= self.a[oi + k - fi] * xi;
            }
        }
    }
    /// Vetor do espaço nulo associado ao pivô pulado `s` (z_s = 1, só índices < s), na ordem interna.
    pub fn null_vec(&self, s: usize) -> Vec<(usize, f64)> {
        let (fs, os) = (self.first[s], self.off[s]);
        let mut b = vec![0.0; s];
        for k in fs..s {
            b[k] = self.a[os + k - fs];
        }
        let mut out = vec![(s, 1.0)];
        for i in (0..s).rev() {
            if self.skip[i] || b[i] == 0.0 {
                continue;
            }
            let (fi, oi) = (self.first[i], self.off[i]);
            let yi = b[i] / self.a[oi + i - fi];
            out.push((i, -yi));
            for k in fi..i {
                b[k] -= self.a[oi + k - fi] * yi;
            }
        }
        out
    }
}

/// Reverse Cuthill–McKee: devolve pos[v] (nova posição de cada vértice).
pub fn rcm(adj: &[Vec<usize>]) -> Vec<usize> {
    let n = adj.len();
    let mut seen = vec![false; n];
    let mut order = Vec::with_capacity(n);
    let mut by_deg: Vec<usize> = (0..n).collect();
    by_deg.sort_by_key(|&v| adj[v].len());
    for &s in &by_deg {
        if seen[s] {
            continue;
        }
        seen[s] = true;
        let start = order.len();
        order.push(s);
        let mut h = start;
        while h < order.len() {
            let v = order[h];
            h += 1;
            let mut nb: Vec<usize> = adj[v].iter().copied().filter(|&u| !seen[u]).collect();
            nb.sort_by_key(|&u| adj[u].len());
            nb.dedup();
            for u in nb {
                if !seen[u] {
                    seen[u] = true;
                    order.push(u);
                }
            }
        }
    }
    order.reverse();
    let mut pos = vec![0; n];
    for (i, &v) in order.iter().enumerate() {
        pos[v] = i;
    }
    pos
}

#[cfg(test)]
mod t {
    use super::*;
    #[test]
    fn chol_solve_and_null() {
        // A = J'J com J = [[1,1,0],[0,1,1]] -> posto 2, nulo ~ (1,-1,1)
        let mut s = Sky::new(vec![0, 0, 1]);
        let j = [[1.0, 1.0, 0.0], [0.0, 1.0, 1.0]];
        for r in &j {
            for a in 0..3 {
                for b in 0..=a {
                    if b >= s.first[a] {
                        s.add(a, b, r[a] * r[b]);
                    }
                }
            }
        }
        let mut f = s.clone();
        f.chol(1e-10);
        assert_eq!(f.skip, vec![false, false, true]);
        let z = f.null_vec(2);
        let mut v = [0.0; 3];
        for (i, x) in z {
            v[i] = x;
        }
        for r in &j {
            assert!((r[0] * v[0] + r[1] * v[1] + r[2] * v[2]).abs() < 1e-12);
        }
        let mut g = s.clone();
        g.add_diag(1.0);
        g.chol(0.0);
        let mut b = vec![1.0, 2.0, 3.0];
        g.solve(&mut b);
        // (A+I) x = (1,2,3): A+I = [[2,1,0],[1,3,1],[0,1,2]]
        let r = [2.0 * b[0] + b[1], b[0] + 3.0 * b[1] + b[2], b[1] + 2.0 * b[2]];
        assert!((r[0] - 1.0).abs() < 1e-12 && (r[1] - 2.0).abs() < 1e-12 && (r[2] - 3.0).abs() < 1e-12);
    }
}
