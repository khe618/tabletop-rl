//! `product(x, w)`: what `x @ w` is in numpy, for two float32 matrices.
//!
//! numpy in a web page has no BLAS and multiplies about ten times slower than this. Half or
//! more of what goes into a layer is zero (observations are mostly flags, and ReLU cuts the
//! rest), so rows of `w` that would be multiplied by zero are skipped.

use std::borrow::Cow;

use numpy::ndarray::Array2;
use numpy::{IntoPyArray, PyArray2, PyReadonlyArray2, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// Adds to `y` four rows of `w`, each times its factor.
#[inline(always)]
fn add4(y: &mut [f32], f: [f32; 4], w: [&[f32]; 4]) {
    let n = y.len();
    let [a, b, c, d] = w.map(|r| &r[..n]);
    for j in 0..n {
        y[j] += f[0] * a[j] + f[1] * b[j] + f[2] * c[j] + f[3] * d[j];
    }
}

fn multiply(x: &[f32], w: &[f32], inner: usize, cols: usize, out: &mut [f32]) {
    let mut on: Vec<usize> = Vec::with_capacity(inner);
    for (x, y) in x.chunks_exact(inner).zip(out.chunks_exact_mut(cols)) {
        on.clear();
        on.extend((0..inner).filter(|&k| x[k] != 0.0));
        let row = |k: usize| &w[k * cols..(k + 1) * cols];
        let mut fours = on.chunks_exact(4);
        for k in &mut fours {
            add4(y, [x[k[0]], x[k[1]], x[k[2]], x[k[3]]], [row(k[0]), row(k[1]), row(k[2]), row(k[3])]);
        }
        for &k in fours.remainder() {
            y.iter_mut().zip(row(k)).for_each(|(y, w)| *y += x[k] * w);
        }
    }
}

/// Row after row, copied only if they don't lie like that already.
fn rows_of<'a>(m: &'a PyReadonlyArray2<'_, f32>) -> Cow<'a, [f32]> {
    match m.as_slice() {
        Ok(rows) if m.is_c_contiguous() => Cow::Borrowed(rows),
        _ => m.as_array().iter().copied().collect(),
    }
}

#[pyfunction]
fn product<'py>(py: Python<'py>, x: PyReadonlyArray2<'py, f32>, w: PyReadonlyArray2<'py, f32>) -> PyResult<Bound<'py, PyArray2<f32>>> {
    let ([rows, inner], [other, cols]) = ([x.shape()[0], x.shape()[1]], [w.shape()[0], w.shape()[1]]);
    if inner != other {
        return Err(PyValueError::new_err(format!("{rows} x {inner} times {other} x {cols}")));
    }
    let mut out = vec![0.0; rows * cols];
    if inner > 0 && cols > 0 {
        multiply(&rows_of(&x), &rows_of(&w), inner, cols, &mut out);
    }
    let out = Array2::from_shape_vec((rows, cols), out).expect("made to fit");
    Ok(out.into_pyarray(py))
}

#[pymodule]
fn dense_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(product, m)?)
}
