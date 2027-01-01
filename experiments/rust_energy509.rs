//! Isolated typed-energy multiset kernel; never linked into the simulator.
use std::io::{self, Read, Write};
use std::time::Instant;

fn payable(owned: &[u8], cost: &[u8], total: i16) -> Result<bool, &'static str> {
    let mut counts = [0u16; 9];
    for &kind in owned {
        if kind >= 9 { return Err("invalid energy id"); }
        counts[kind as usize] += 1;
    }
    if cost.iter().any(|&kind| kind >= 9) { return Err("invalid cost id"); }
    if (owned.len() as i16) < total { return Ok(false); }
    for &kind in cost {
        if kind == 8 { continue; } // colorless is not a typed requirement
        let n = &mut counts[kind as usize];
        if *n == 0 { return Ok(false); }
        *n -= 1;
    }
    Ok(true)
}

fn evaluate(input: &[u8]) -> Result<Vec<u8>, &'static str> {
    let mut result = Vec::new();
    let mut i = 0;
    while i < input.len() {
        if input.len()-i < 4 { return Err("truncated header"); }
        let a = input[i] as usize;
        let b = input[i+1] as usize;
        let total = i16::from_le_bytes([input[i+2],input[i+3]]);
        i += 4;
        if input.len()-i < a+b { return Err("truncated row"); }
        result.push(u8::from(payable(&input[i..i+a], &input[i+a..i+a+b], total)?));
        i += a+b;
    }
    Ok(result)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input)?;
    let start=Instant::now();
    let result=evaluate(&input).map_err(|e| io::Error::new(io::ErrorKind::InvalidData,e))?;
    eprintln!("KERNEL_NS {}",start.elapsed().as_nanos());
    io::stdout().write_all(&result)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn typed_and_generic() {
        assert_eq!(payable(&[0,1],&[0,8],2),Ok(true));
        assert_eq!(payable(&[0,1],&[0,0],2),Ok(false));
        assert_eq!(payable(&[0],&[8],2),Ok(false));
        assert_eq!(payable(&[],&[], -1),Ok(true));
    }
    #[test] fn malformed() {
        assert!(evaluate(&[1]).is_err());
        assert!(evaluate(&[1,0,0,0]).is_err());
        assert!(payable(&[9],&[],0).is_err());
        assert!(payable(&[],&[9],0).is_err());
    }
}
