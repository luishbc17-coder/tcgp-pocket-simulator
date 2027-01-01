// Research-only compact ordered board projection. No RNG or game-rule decisions.
use std::slice;
const WIDTH: usize = 42;
const MAX_ENERGY: usize = 32;
type Row = [u8; WIDTH];
fn projected(data: &[u8]) -> Option<Vec<u8>> {
    // mode, n, zone, attach?, retreat?, limit, cost, turn:i32; followed by rows
    if data.len()<11 { return None; }
    let (mode,n,zone,attach,retreat,limit,cost)=(data[0],data[1] as usize,data[2],data[3],data[4],data[5] as usize,data[6] as usize);
    if mode>1 || n==0 || n>8 || zone>=9 || attach>1 || retreat>1 || limit==0 || limit>8 || data.len()!=11+n*WIDTH {return None;}
    let turn=&data[7..11];
    let mut base=Vec::<Row>::with_capacity(n);
    for (i,chunk) in data[11..].chunks_exact(WIDTH).enumerate() {
        let r:Row=chunk.try_into().ok()?;
        let len=r[1] as usize;
        if r[0] as usize!=i || len>=MAX_ENERGY || r[2..2+len].iter().any(|&x|x>=9) || r[2+len..34].iter().any(|&x|x!=0){return None;}
        base.push(r);
    }
    fn add(mut r:Row, zone:u8)->Row {let len=r[1] as usize;r[2+len]=zone;r[1]+=1;r}
    let mut out=Vec::new();
    if mode==1 {
        for &r in &base {out.extend_from_slice(&r);out.extend_from_slice(&add(r,zone));}
        return Some(out)
    }
    // Existing Python rules authoritatively supply retreat permission and cost.
    let count=if attach==1 {n.min(limit)} else {0};
    for a in 0..=count {
        let mut board=base.clone();
        if a>0 {board[a-1]=add(board[a-1],zone);}
        let max_r=if retreat==1 && board[0][1] as usize>=cost {n.min(limit)-1} else {0};
        for r in 0..=max_r {
            let mut b=board.clone();
            if r>0 {
                let len=b[0][1] as usize;
                b[0].copy_within(2+cost..2+len,2);
                b[0][1]=(len-cost) as u8;
                b[0][2+len-cost..34].fill(0);
                let mut new=b.remove(r);new[38..42].copy_from_slice(turn);b.insert(0,new);
            }
            out.extend_from_slice(&[if a==0 {255} else {(a-1) as u8},if r==0 {255} else {r as u8},if r==0 {0} else {cost as u8},n as u8]);
            for row in b {out.extend_from_slice(&row);}
        }
    }
    Some(out)
}
#[no_mangle]
pub unsafe extern "C" fn project_525(input:*const u8,len:usize,output:*mut u8,cap:usize)->isize {
    if input.is_null() || output.is_null() || len>4096 || cap>65536 {return -1;}
    let data=slice::from_raw_parts(input,len);
    match projected(data) {
        Some(v) if v.len()<=cap => {std::ptr::copy_nonoverlapping(v.as_ptr(),output,v.len());v.len() as isize},
        _=>-1
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn malformed() {assert!(projected(&[]).is_none());assert!(projected(&[0;11]).is_none());}
    #[test] fn future_and_reorder() {
        let mut input=vec![0,2,3,1,1,2,1,7,0,0,0];
        let mut a=[0u8;WIDTH];a[1]=1;a[2]=2;
        let mut b=[0u8;WIDTH];b[0]=1;
        input.extend(a);input.extend(b);
        let out=projected(&input).unwrap();
        assert_eq!(out.len(),6*(4+2*WIDTH));
        assert_eq!(&out[88..92], &[255,1,1,2]);
        assert_eq!(out[92],1);assert_eq!(out[130],7);
        assert_eq!(out[134],0);assert_eq!(out[135],0);
        input[0]=1;let f=projected(&input).unwrap();
        assert_eq!(f.len(),4*WIDTH);assert_eq!(f[WIDTH+1],2);assert_eq!(f[WIDTH+3],3);
    }
}
