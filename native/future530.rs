// Entire plain-attack future-candidate evaluation; returns only stable winner.
// All effectful candidates and support/legality checks outside this block stay Python.
use std::slice;
const W:usize=27;
fn solve(data:&[i32])->Option<[i32;4]> {
    if data.len()<2 {return None;}
    let zone=data[0];let n=data[1];
    if !(0..9).contains(&zone) || !(0..=4096).contains(&n) || data.len()!=2+n as usize*W{return None;}
    let mut best=[-1,0,0,0];let mut best_order=(i32::MAX,i32::MAX,i32::MAX);
    for (idx,r) in data[2..].chunks_exact(W).enumerate() {
        let (owned,required)=(&r[..9],&r[9..18]);
        let (total,base,hp,points,flags,reduce,penalty,group,attack)=(r[18],r[19],r[20],r[21],r[22],r[23],r[24],r[25],r[26]);
        if owned.iter().chain(required).any(|&x|!(0..=255).contains(&x)) || required[8]!=0 ||
            !(0..=256).contains(&total) || !(0..=10000).contains(&base) || !(1..=10000).contains(&hp) ||
            !(0..=10).contains(&points) || !(0..=15).contains(&flags) || !(0..=10000).contains(&reduce) ||
            !(0..=100000).contains(&penalty) || group<0 || attack<0{return None;}
        let mut dmg=base;
        if flags&1!=0{dmg=(dmg-30).max(0);}
        if dmg>0 && flags&2!=0 {dmg=if flags&4!=0 {2*dmg} else {dmg+20};}
        dmg=if flags&8!=0 {0} else {(dmg-reduce).max(0)};
        let ko=(dmg>=hp && dmg>0) as i32;
        let raw=9*dmg.min(hp)+ko*(1500+550*(points-1).max(0));
        for attach in 0..=1 {
            if owned.iter().sum::<i32>()+attach<total ||
                (0..9).any(|j|owned[j]+(if j==zone as usize {attach}else{0})<required[j]) {continue;}
            let score=raw-penalty-30*attach;
            let order=(group,attach,attack);
            if best[0]<0 || score>best[2] || score==best[2] && order<best_order {
                best=[idx as i32,attach,score,ko];best_order=order;
            }
        }
    }
    Some(best)
}
#[no_mangle]
pub unsafe extern "C" fn future_530(input:*const i32,len:usize,output:*mut i32,cap:usize)->i32 {
    if input.is_null() || output.is_null() || cap<4 || len>2+4096*W{return -1;}
    match solve(slice::from_raw_parts(input,len)) {
        Some(v)=>{std::ptr::copy_nonoverlapping(v.as_ptr(),output,4);0},None=>-1
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn malformed(){assert!(solve(&[]).is_none());assert!(solve(&[9,0]).is_none());}
    #[test] fn attach_legal_and_tie(){
        let mut r=[0;W];r[9+2]=1;r[18]=1;r[19]=60;r[20]=50;r[21]=1;
        let mut v=vec![2,2];v.extend(r);r[26]=1;v.extend(r);
        assert_eq!(solve(&v),Some([0,1,1920,1]));
    }
}
