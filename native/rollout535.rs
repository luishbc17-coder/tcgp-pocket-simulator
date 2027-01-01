// Research vertical slice: complete owned continuation for preflighted mono-energy basic states.
// No cross-language callbacks, no hidden randomness: consume supplied Python choice tape.
use std::slice;
const MAX_TURNS:i32=30;
#[derive(Clone)] struct Attack {cost:i32,mask:i32,damage:i32,coin:i32}
#[derive(Clone)] struct Card {hp:i32,points:i32,retreat:i32,element:i32,weakness:i32,kind:i32,stage:i32,name:i32,parent:i32,attacks:Vec<Attack>}
#[derive(Clone)] struct Mon {card:usize,damage:i32,energy:i32,entered:i32,active_at:i32,evolved:i32,stack:Vec<usize>}
struct Player {zone:i32,points:i32,turns:i32,used:i32,retreated:i32,available:i32,discard_energy:i32,supporter:i32,items:Vec<usize>,deck:Vec<usize>,hand:Vec<usize>,discard:Vec<usize>,active:Option<Mon>,bench:Vec<Mon>}
struct State {turn:i32,current:usize,first:usize,winner:i32,finished:bool,consumed:usize,p:[Player;2]}
struct Read<'a>{s:&'a[i32],i:usize}
impl<'a> Read<'a>{
 fn get(&mut self)->Option<i32>{let v=*self.s.get(self.i)?;self.i+=1;Some(v)}
 fn range(&mut self,l:i32,h:i32)->Option<i32>{let v=self.get()?;if l<=v&&v<=h{Some(v)}else{None}}
 fn cards(&mut self,n:usize)->Option<Vec<usize>>{let count=self.range(0,20)?;let mut x=Vec::new();for _ in 0..count{x.push(self.range(0,n as i32-1)? as usize)}Some(x)}
 fn mon(&mut self,c:&[Card],turn:i32)->Option<Mon>{let card=self.range(0,c.len() as i32-1)? as usize;Some(Mon{card,damage:self.range(0,c[card].hp-1)?,energy:self.range(0,30)?,entered:self.range(-1,turn)?,active_at:self.range(-1,turn)?,evolved:self.range(-1,turn)?,stack:self.cards(c.len())?})}
 fn player(&mut self,c:&[Card],turn:i32)->Option<Player>{
  let zone=self.range(0,7)?;let points=self.range(0,2)?;let turns=self.range(0,30)?;let used=self.range(0,1)?;let retreated=self.range(0,1)?;let available=self.range(0,1)?;let discard_energy=self.range(0,60)?;let supporter=self.range(0,1)?;
  let deck=self.cards(c.len())?;let hand=self.cards(c.len())?;let discard=self.cards(c.len())?;let items=self.cards(c.len())?;
  if hand.len()>10 || self.range(1,1)?!=1{return None;}
  let active=Some(self.mon(c,turn)?);let count=self.range(0,3)?;let mut bench=Vec::new();
  for _ in 0..count{bench.push(self.mon(c,turn)?)}
  if deck.len()+hand.len()+discard.len()+items.len()+1+bench.len()+active.as_ref()?.stack.len()+bench.iter().map(|m|m.stack.len()).sum::<usize>()>20{return None;}
  Some(Player{zone,points,turns,used,retreated,available,discard_energy,supporter,items,deck,hand,discard,active,bench})
 }
}
fn mon_row(m:&Mon,out:&mut Vec<i32>){out.extend([m.card as i32,m.damage,m.energy,m.entered,m.active_at,m.evolved]);list_row(&m.stack,out);}
fn list_row(x:&[usize],out:&mut Vec<i32>){out.push(x.len() as i32);out.extend(x.iter().map(|&v|v as i32));}
fn frame(s:&State,out:&mut Vec<i32>){
 let offset=out.len();out.push(0);
 out.extend([s.turn,s.current as i32,s.first as i32,s.winner,s.finished as i32,s.consumed as i32]);
 for p in &s.p {
  out.extend([p.zone,p.points,p.turns,p.used,p.retreated,p.available,p.discard_energy,p.supporter]);
  list_row(&p.deck,out);list_row(&p.hand,out);list_row(&p.discard,out);list_row(&p.items,out);
  out.push(p.active.is_some() as i32);if let Some(m)=&p.active{mon_row(m,out)}
  out.push(p.bench.len() as i32);for m in &p.bench{mon_row(m,out)}
 }
 out[offset]=(out.len()-offset-1) as i32;
}
fn best_attack(m:&Mon,zone:i32,c:&[Card])->Option<usize>{
 let mut best=None;let mut val=-1;
 for (i,a) in c[m.card].attacks.iter().enumerate(){
  if m.energy>=a.cost && (a.mask & !(1<<zone))==0 {
   let v=a.damage+15*(a.coin==1) as i32;
   if v>val {val=v;best=Some(i)}
  }
 }
 best
}
fn step(s:&mut State,c:&[Card],tape:&[i32])->Option<()> {
 let i=s.current;let j=1-i;let first_turn=s.turn==0 && i==s.first;
 let p=&mut s.p[i];p.turns+=1;p.supporter=0;p.used=0;p.retreated=0;p.available=if first_turn{0}else{1};
 if !first_turn && p.hand.len()<10 {if let Some(card)=p.deck.pop(){p.hand.push(card)}}
 if let Some(k)=p.hand.iter().position(|&id|c[id].kind==1){p.hand.remove(k);p.supporter=1;for _ in 0..2{if p.hand.len()<10{if let Some(id)=p.deck.pop(){p.hand.push(id)}}}}
 while p.active.as_ref()?.damage>0{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==2){p.items.push(p.hand.remove(k));let m=p.active.as_mut()?;m.damage=(m.damage-20).max(0);}else{break;}}
 while p.bench.len()<3{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==0 && c[id].stage==0){let card=p.hand.remove(k);p.bench.push(Mon{card,damage:0,energy:0,entered:s.turn,active_at:-1,evolved:-1,stack:Vec::new()});}else{break;}}
 if p.turns>1{for m in p.active.iter_mut().chain(p.bench.iter_mut()){if m.entered==s.turn||m.evolved==s.turn{continue;}let old=&c[m.card];if let Some(k)=p.hand.iter().position(|&id|c[id].kind==0&&c[id].stage==old.stage+1&&c[id].parent==old.name&&c[id].hp>m.damage){m.stack.push(m.card);m.card=p.hand.remove(k);m.evolved=s.turn;}}}
 if !first_turn {p.active.as_mut()?.energy+=1;p.used=1;p.available=0;}
 let active=p.active.as_ref()?;
 if best_attack(active,p.zone,c).is_none() && active.energy>=c[active.card].retreat{
  let mut target=None;let mut score=-1;
  for (k,m) in p.bench.iter().enumerate(){if let Some(a)=best_attack(m,p.zone,c){
   let at=&c[m.card].attacks[a];let v=at.damage+15*(at.coin==1) as i32;if v>score{target=Some(k);score=v;}
  }}
  if let Some(k)=target{
   let mut old=p.active.take()?;let cost=c[old.card].retreat;old.energy-=cost;p.discard_energy+=cost;
   let mut new=p.bench.remove(k);new.active_at=s.turn;p.active=Some(new);p.bench.push(old);p.retreated=1;
  }
 }
 let a=p.active.as_ref()?;
 let mut hit=None;
 if let Some(k)=best_attack(a,p.zone,c){
  let attack=&c[a.card].attacks[k];let mut damage=attack.damage;
  if attack.coin==1 {damage+=30*(*tape.get(s.consumed)?);s.consumed+=1}
  if attack.coin==2{damage+=30*p.bench.len() as i32;}
  let element=c[a.card].element;
  if attack.coin==3{let m=p.active.as_mut()?;m.damage=(m.damage-30).max(0);}
  if attack.coin==4&&p.hand.len()<10{if let Some(card)=p.deck.pop(){p.hand.push(card);}}
  hit=Some((damage,element));
 }
 if let Some((mut damage,element))=hit{
  let foe=s.p[j].active.as_mut()?;
  if damage>0 && element==c[foe.card].weakness {damage+=20;}
  foe.damage+=damage;
  if foe.damage>=c[foe.card].hp{
   let knocked=s.p[j].active.take()?;s.p[j].discard_energy+=knocked.energy;s.p[j].discard.extend(knocked.stack);s.p[j].discard.push(knocked.card);
   s.p[i].points+=c[knocked.card].points;
   if s.p[i].points>=3 || s.p[j].bench.is_empty(){s.finished=true;s.winner=i as i32;}
   else{
    let mut best=0;let mut priority=(-1,-1);
    for (k,m) in s.p[j].bench.iter().enumerate(){let v=(m.energy,c[m.card].hp-m.damage);if v>priority{priority=v;best=k;}}
    let mut neo=s.p[j].bench.remove(best);neo.active_at=s.turn;s.p[j].active=Some(neo);
   }
  }
 }
 s.turn+=1;
 if !s.finished && s.turn>=MAX_TURNS{s.finished=true;s.winner=-1;}
 else if !s.finished{s.current=j;}
 Some(())
}
fn run(input:&[i32])->Option<Vec<i32>>{
 let mut r=Read{s:input,i:0};if r.get()?!=540{return None;}
 let count=r.range(1,80)?;let mut cards=Vec::new();
 for _ in 0..count{
  let kind=r.range(0,2)?;let stage=r.range(0,2)?;let name=r.range(0,79)?;let parent=r.range(-1,79)?;let hp=r.range(if kind==0{1}else{0},500)?;let points=r.range(if kind==0{1}else{0},3)?;let retreat=r.range(0,10)?;let element=r.range(0,8)?;let weakness=r.range(-1,8)?;let n=r.range(if kind==0{1}else{0},4)?;let mut attacks=Vec::new();
  for _ in 0..n{let cost=r.range(0,10)?;let mask=r.range(0,255)?;let damage=r.range(0,500)?;let coin=r.range(0,4)?;attacks.push(Attack{cost,mask,damage,coin});}
  cards.push(Card{hp,points,retreat,element,weakness,kind,stage,name,parent,attacks});
 }
 let turn=r.range(0,MAX_TURNS-1)?;let current=r.range(0,1)? as usize;let first=r.range(0,1)? as usize;
 let p0=r.player(&cards,turn)?;let p1=r.player(&cards,turn)?;
 let tape_n=r.range(MAX_TURNS,MAX_TURNS)?;let mut tape=Vec::new();for _ in 0..tape_n{tape.push(r.range(0,1)?)}
 if r.i!=input.len() || current!=(first+(turn as usize)%2)%2{return None;}
 let mut s=State{turn,current,first,winner:-1,finished:false,consumed:0,p:[p0,p1]};
 let mut out=Vec::new();frame(&s,&mut out);
 while !s.finished{step(&mut s,&cards,&tape)?;frame(&s,&mut out);}
 Some(out)
}
#[no_mangle] pub unsafe extern "C" fn rollout_535(input:*const i32,len:usize,output:*mut i32,cap:usize)->isize{
 if input.is_null()||output.is_null()||len>16384||cap>65536{return -1;}
 match run(slice::from_raw_parts(input,len)){Some(v) if v.len()<=cap=>{std::ptr::copy_nonoverlapping(v.as_ptr(),output,v.len());v.len() as isize},_=>-1}
}
#[cfg(test)] mod tests{
 use super::*;
 #[test] fn rejects_invalid(){assert!(run(&[]).is_none());assert!(run(&[540,1,0]).is_none());}
}

