// Research vertical slice: complete owned continuation for preflighted mono-energy basic states.
// No cross-language callbacks, no hidden randomness: consume supplied Python choice tape.
use std::slice;
const MAX_TURNS:i32=30;
const MAX_WORDS:i32=2048;
#[derive(Clone)] struct Attack {cost:i32,mask:i32,damage:i32,coin:i32,flips:i32,per_passive:i32,typed_energy:i32,per_head:i32,add:i32,metric:i32,threshold:i32,multiplier:i32,replace:i32,discard_mode:i32,discard_n:i32,discard_type:i32,heal:i32,draw_self:i32,draw_foe:i32}
#[derive(Clone)] struct Card {hp:i32,points:i32,retreat:i32,element:i32,weakness:i32,kind:i32,stage:i32,name:i32,parent:i32,switch_stage:i32,damaged:i32,retreat_discount:i32,passive:i32,stadium_flips:i32,stadium_cap:i32,stadium_draw:i32,end_floor:i32,end_heal:i32,plaza:i32,training:i32,is_ex:i32,mart:i32,heal:i32,heal_mode:i32,heal_type:i32,heal_stage:i32,heal_group:i32,attacks:Vec<Attack>}
#[derive(Clone)] struct Mon {card:usize,damage:i32,energy:i32,entered:i32,active_at:i32,evolved:i32,stack:Vec<usize>}
struct Player {zone:i32,points:i32,turns:i32,used:i32,retreated:i32,available:i32,discard_energy:i32,supporter:i32,discount:i32,stadium_used:i32,draw_mask:i32,items:Vec<usize>,deck:Vec<usize>,hand:Vec<usize>,discard:Vec<usize>,active:Option<Mon>,bench:Vec<Mon>}
struct State {turn:i32,current:usize,first:usize,winner:i32,finished:bool,consumed:usize,coins:usize,stadium:Option<usize>,p:[Player;2]}
struct Read<'a>{s:&'a[i32],i:usize}
impl<'a> Read<'a>{
 fn get(&mut self)->Option<i32>{let v=*self.s.get(self.i)?;self.i+=1;Some(v)}
 fn range(&mut self,l:i32,h:i32)->Option<i32>{let v=self.get()?;if l<=v&&v<=h{Some(v)}else{None}}
 fn cards(&mut self,n:usize)->Option<Vec<usize>>{let count=self.range(0,20)?;let mut x=Vec::with_capacity(count as usize);for _ in 0..count{x.push(self.range(0,n as i32-1)? as usize)}Some(x)}
 fn mon(&mut self,c:&[Card],turn:i32)->Option<Mon>{let card=self.range(0,c.len() as i32-1)? as usize;Some(Mon{card,damage:self.range(0,c[card].hp-1)?,energy:self.range(0,30)?,entered:self.range(-1,turn)?,active_at:self.range(-1,turn)?,evolved:self.range(-1,turn)?,stack:self.cards(c.len())?})}
 fn player(&mut self,c:&[Card],turn:i32)->Option<Player>{
  let zone=self.range(0,7)?;let points=self.range(0,2)?;let turns=self.range(0,30)?;let used=self.range(0,1)?;let retreated=self.range(0,1)?;let available=self.range(0,1)?;let discard_energy=self.range(0,60)?;let supporter=self.range(0,1)?;let discount=self.range(0,40)?;let stadium_used=self.range(0,1)?;let draw_mask=self.range(0,(1<<14)|(1<<15))?;if draw_mask&!((1<<14)|(1<<15))!=0{return None;}
  let deck=self.cards(c.len())?;let hand=self.cards(c.len())?;let discard=self.cards(c.len())?;let items=self.cards(c.len())?;
  if hand.len()>10 || self.range(1,1)?!=1{return None;}
  let active=Some(self.mon(c,turn)?);let count=self.range(0,3)?;let mut bench=Vec::new();
  for _ in 0..count{bench.push(self.mon(c,turn)?)}
  if deck.len()+hand.len()+discard.len()+items.len()+1+bench.len()+active.as_ref()?.stack.len()+bench.iter().map(|m|m.stack.len()).sum::<usize>()>20{return None;}
  Some(Player{zone,points,turns,used,retreated,available,discard_energy,supporter,discount,stadium_used,draw_mask,items,deck,hand,discard,active,bench})
 }
}
fn mon_row(m:&Mon,out:&mut Vec<i32>){out.extend([m.card as i32,m.damage,m.energy,m.entered,m.active_at,m.evolved]);list_row(&m.stack,out);}
fn list_row(x:&[usize],out:&mut Vec<i32>){out.push(x.len() as i32);out.extend(x.iter().map(|&v|v as i32));}
fn frame(s:&State,out:&mut Vec<i32>){
 let offset=out.len();out.push(0);
 out.extend([s.turn,s.current as i32,s.first as i32,s.winner,s.finished as i32,s.coins as i32,s.consumed as i32,s.stadium.map_or(-1,|id|id as i32)]);
 for p in &s.p {
  out.extend([p.zone,p.points,p.turns,p.used,p.retreated,p.available,p.discard_energy,p.supporter,p.discount,p.stadium_used,p.draw_mask]);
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
// Exact CPython randbelow for n <= 2^31: high bits, rejection, one 32-bit word per attempt.
fn below(n:usize,tape:&[i32],pos:&mut usize)->Option<usize>{
 if n==0||n>i32::MAX as usize{return None;}
 let k=usize::BITS-n.leading_zeros();
 loop{let word=*tape.get(*pos)? as u32;*pos+=1;let v=(word>>(32-k)) as usize;if v<n{return Some(v);}}
}
fn shuffle(x:&mut [usize],tape:&[i32],pos:&mut usize)->Option<()>{
 for i in (1..x.len()).rev(){let j=below(i+1,tape,pos)?;x.swap(i,j);}Some(())
}
fn draw(p:&mut Player,n:usize){for _ in 0..n{if p.hand.len()<10{if let Some(id)=p.deck.pop(){p.hand.push(id)}}}}
// Parameterized family: all voluntary and forced switches share one state transition.
fn switch_target(rule:&Card,opponent:&Player,c:&[Card])->Option<usize>{
 let active=opponent.active.as_ref()?;
 if rule.switch_stage==-2 || (rule.switch_stage>=0&&c[active.card].stage!=rule.switch_stage){return None;}
 let mut best=None;let mut score=(-1,i32::MIN);
 for (k,m) in opponent.bench.iter().enumerate(){
  if rule.damaged==1&&m.damage==0{continue;}
  let value=if rule.damaged==1{(m.damage,-(c[m.card].hp-m.damage))}else{(m.energy,c[m.card].hp-m.damage)};
  if value>score{score=value;best=Some(k);}
 }best
}
fn swap_active(p:&mut Player,k:usize,turn:i32)->Option<()>{
 if k>=p.bench.len(){return None;}let old=p.active.take()?;let mut incoming=p.bench.remove(k);
 incoming.active_at=turn;p.active=Some(incoming);p.bench.push(old);Some(())
}
fn can_heal(rule:&Card,p:&Player,c:&[Card])->bool{
 if rule.heal==0{return false;}
 if rule.heal_group==1{return p.zone==rule.heal_type&&p.active.iter().chain(p.bench.iter()).any(|m|m.damage>0&&m.energy>0);}
 p.active.as_ref().map_or(false,|m|m.damage>0&&(rule.heal_type<0||c[m.card].element==rule.heal_type)&&(rule.heal_stage<0||c[m.card].stage==rule.heal_stage))
}
fn rising_target(p:&Player,c:&[Card])->Option<usize>{
 let mut mask=0;for m in p.active.iter().chain(p.bench.iter()){mask|=1u32<<c[m.card].element;}
 if mask.count_ones()<3{return None;}
 let mut best=None;let mut score=(-1,-1);
 for (k,m) in p.bench.iter().enumerate(){let v=(m.energy,c[m.card].hp-m.damage);if v>score{score=v;best=Some(k);}}best
}
fn step(s:&mut State,c:&[Card],tape:&[i32])->Option<()> {
 let i=s.current;let j=1-i;let first_turn=s.turn==0 && i==s.first;
 let other_hand=s.p[j].hand.len();let (left,right)=s.p.split_at_mut(1);let (p,opponent)=if i==0{(&mut left[0],&mut right[0])}else{(&mut right[0],&mut left[0])};p.turns+=1;p.supporter=0;p.discount=0;p.stadium_used=0;p.draw_mask=0;p.used=0;p.retreated=0;p.available=if first_turn{0}else{1};
 if !first_turn && p.hand.len()<10 {if let Some(card)=p.deck.pop(){p.hand.push(card)}}
 if let Some(k)=p.hand.iter().position(|&id|(14..=19).contains(&c[id].kind)&&s.stadium.map_or(true,|old|c[old].name!=c[id].name)){s.stadium=Some(p.hand.remove(k));p.stadium_used=1;}
 let stadium=s.stadium.map(|id|&c[id]);
 if let Some(rule)=stadium{if rule.stadium_flips>0&&!p.deck.is_empty()&&(p.hand.len() as i32)<rule.stadium_cap{
  let mut heads=0;for _ in 0..rule.stadium_flips{heads+=(below(2,tape,&mut s.consumed)?==0) as i32;s.coins+=1;}
  p.draw_mask|=1<<rule.kind;if heads==rule.stadium_flips{let n=if rule.stadium_draw==0{rule.stadium_cap-p.hand.len() as i32}else{rule.stadium_draw};draw(p,n as usize);}
 }}
 if let Some(k)=p.hand.iter().position(|&id|{let d=&c[id];d.kind==1||d.kind==5||(d.kind==4&&!p.deck.is_empty())||((d.kind==9||d.kind==10)&&switch_target(d,opponent,c).is_some())||(d.kind==13&&!p.bench.is_empty()&&p.active.as_ref().map_or(false,|m|best_attack(m,p.zone,c).is_none()&&c[m.card].retreat>0))}){
  let id=p.hand.remove(k);let rule=&c[id];let kind=rule.kind;p.supporter=1;
  if kind==1{draw(p,2);}
  else if kind==5{p.deck.append(&mut p.hand);shuffle(&mut p.deck,tape,&mut s.consumed)?;draw(p,other_hand);}
  else if kind==13{p.discount+=rule.retreat_discount;}
  else if kind==9||kind==10{let k=switch_target(rule,opponent,c)?;swap_active(opponent,k,s.turn)?;}
  else {let mut viewed=Vec::new();for _ in 0..3{if let Some(id)=p.deck.pop(){viewed.push(id);}}
   let priority=|id:usize|{let d=&c[id];(match d.kind{0=>4,2|3|6|7|8|11|12|20..=23=>3,14..=19=>0,_=>2},d.stage,d.hp)};
   let mut chosen=0;for k in 1..viewed.len(){if priority(viewed[k])>priority(viewed[chosen]){chosen=k;}}
   p.hand.push(viewed.remove(chosen));p.deck.extend(viewed);shuffle(&mut p.deck,tape,&mut s.consumed)?;
  }
 }else if let Some(k)=p.hand.iter().position(|&id|{let d=&c[id];matches!(d.kind,24..=27)&&can_heal(d,p,c)||d.kind==28&&p.deck.iter().any(|&x|c[x].mart==1)||d.kind==29&&rising_target(p,c).is_some()}){
  let id=p.hand.remove(k);let d=&c[id];p.supporter=1;
  if d.kind==28{
   let mut pool:Vec<usize>=p.deck.iter().enumerate().filter(|(_,x)|c[**x].mart==1).map(|(i,_)|i).collect();
   let n=pool.len();let count=2.min(n).min(10-p.hand.len());let mut slots=Vec::with_capacity(count);
   for i in 0..count{let j=below(n-i,tape,&mut s.consumed)?;slots.push(pool[j]);pool[j]=pool[n-i-1];}
   p.hand.extend(slots.iter().map(|&j|p.deck[j]));slots.sort_unstable();for &j in slots.iter().rev(){p.deck.remove(j);}
  }else if d.kind==29{let k=rising_target(p,c)?;swap_active(p,k,s.turn)?;}
  else if d.heal_group==1{for m in p.active.iter_mut().chain(p.bench.iter_mut()){if m.energy>0{m.damage=(m.damage-d.heal).max(0);}}}
  else{let m=p.active.as_mut()?;m.damage=(m.damage-d.heal).max(0);}
 }
 if let Some(k)=p.hand.iter().position(|&id|matches!(c[id].kind,11|12)&&switch_target(&c[id],opponent,c).is_some()){
  let id=p.hand.remove(k);p.items.push(id);let target=switch_target(&c[id],opponent,c)?;swap_active(opponent,target,s.turn)?;
 }
 loop{let basics:Vec<usize>=p.deck.iter().copied().filter(|&id|c[id].kind==0&&c[id].stage==0).collect();
  if basics.is_empty(){break;}
  if let Some(k)=p.hand.iter().position(|&id|c[id].kind==3){
   let found=basics[below(basics.len(),tape,&mut s.consumed)?];
   let loc=p.deck.iter().position(|&id|id==found)?;p.deck.remove(loc);p.items.push(p.hand.remove(k));p.hand.push(found);
  }else{break;}
 }
 if opponent.hand.len()>3{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==7){p.items.push(p.hand.remove(k));opponent.deck.append(&mut opponent.hand);shuffle(&mut opponent.deck,tape,&mut s.consumed)?;draw(opponent,3);}}
 while p.active.as_ref()?.damage>0{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==2){p.items.push(p.hand.remove(k));let m=p.active.as_mut()?;m.damage=(m.damage-20).max(0);}else{break;}}
 while p.active.as_ref()?.damage>0&&p.active.as_ref()?.energy>0{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==8){p.items.push(p.hand.remove(k));let m=p.active.as_mut()?;m.damage=(m.damage-40).max(0);below(m.energy as usize,tape,&mut s.consumed)?;m.energy-=1;p.discard_energy+=1;}else{break;}}
 for kind in 20..=22{
  let count=p.hand.iter().filter(|&&id|c[id].kind==kind).count();
  for _ in 0..count{
   let k=match p.hand.iter().position(|&id|c[id].kind==kind&&can_heal(&c[id],p,c)){Some(k)=>k,None=>break};
   let id=p.hand.remove(k);let d=&c[id];let mut amount=d.heal;let mut returned=false;
   if d.heal_mode==1{amount=0;loop{let head=below(2,tape,&mut s.consumed)?==0;s.coins+=1;if !head{break;}amount+=d.heal;}}
   if d.heal_mode==2{returned=below(2,tape,&mut s.consumed)?==0;s.coins+=1;}
   let m=p.active.as_mut()?;m.damage=(m.damage-amount).max(0);if returned{p.hand.push(id);}else{p.items.push(id);}
  }
 }
 while p.bench.len()<3{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==0 && c[id].stage==0){let card=p.hand.remove(k);p.bench.push(Mon{card,damage:0,energy:0,entered:s.turn,active_at:-1,evolved:-1,stack:Vec::new()});}else{break;}}
 if p.turns>1{for m in p.active.iter_mut().chain(p.bench.iter_mut()){if m.entered==s.turn||m.evolved==s.turn{continue;}let old=&c[m.card];if let Some(k)=p.hand.iter().position(|&id|c[id].kind==0&&c[id].stage==old.stage+1&&c[id].parent==old.name&&c[id].hp>m.damage){m.stack.push(m.card);m.card=p.hand.remove(k);m.evolved=s.turn;}}}
 if !first_turn {p.active.as_mut()?.energy+=1;p.used=1;p.available=0;}
 let active=p.active.as_ref()?;let plaza=if c[active.card].element==4{stadium.map_or(0,|r|r.plaza)}else{0};
 if best_attack(active,p.zone,c).is_none()&&!p.bench.is_empty(){while c[active.card].retreat>p.discount+plaza{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==6&&c[id].retreat_discount>0){let id=p.hand.remove(k);p.items.push(id);p.discount+=c[id].retreat_discount;}else{break;}}}
 if best_attack(active,p.zone,c).is_none() && active.energy>=(c[active.card].retreat-p.discount-plaza).max(0){
  let mut target=None;let mut score=-1;
  for (k,m) in p.bench.iter().enumerate(){if let Some(a)=best_attack(m,p.zone,c){
   let at=&c[m.card].attacks[a];let v=at.damage+15*(at.coin==1) as i32;if v>score{target=Some(k);score=v;}
  }}
  if let Some(k)=target{
   let old=p.active.as_mut()?;let cost=(c[old.card].retreat-p.discount-plaza).max(0);old.energy-=cost;p.discard_energy+=cost;
   swap_active(p,k,s.turn)?;p.retreated=1;
  }
 }
 let a=p.active.as_ref()?;
 let mut hit=None;
 if let Some(k)=best_attack(a,p.zone,c){
  let attack=&c[a.card].attacks[k];let mut damage=attack.damage;
  if attack.flips>0||attack.per_passive>0||attack.typed_energy>=0{
   let supporters=p.active.iter().chain(p.bench.iter()).filter(|m|c[m.card].passive==1).count() as i32;
   let flips=attack.flips+attack.per_passive*supporters+if attack.typed_energy==p.zone{a.energy}else{0};
   let mut heads=0;for _ in 0..flips{heads+=(below(2,tape,&mut s.consumed)?==0) as i32;s.coins+=1;}
   let amount=if attack.per_head<0{attack.damage}else{attack.per_head};
   damage=if attack.add==1{damage+amount*heads}else{amount*heads};
  }
  if attack.coin==2{damage+=30*p.bench.len() as i32;}
  if attack.coin==11&&stadium.is_some(){damage+=40;}
  if attack.metric>0{
   let foe=opponent.active.as_ref()?;
   let metric=match attack.metric{1=>foe.energy,2=>foe.energy+a.energy,3=>(c[foe.card].passive!=0) as i32,
    4=>(c[foe.card].stage==0) as i32,5=>(c[foe.card].stage>0) as i32,6=>c[foe.card].is_ex,7=>p.points,
    8=>(p.bench.len()+opponent.bench.len()) as i32,9=>a.damage,10=>foe.damage,11=>p.supporter,
    12=>if p.zone==5{a.energy}else{0},13=>if p.zone==1{a.energy}else{0},14=>if p.zone==3{a.energy}else{0},
    15=>if p.zone==3{p.active.iter().chain(p.bench.iter()).map(|m|m.energy).sum()}else{0},
    16=>if p.zone==4{p.active.iter().chain(p.bench.iter()).map(|m|m.energy).sum()}else{0},_=>return None};
   let bonus=attack.multiplier*if attack.threshold<0{metric}else{(metric>=attack.threshold) as i32};
   damage=if attack.replace==1{bonus}else{damage+bonus};
  }
  if damage>0&&c[a.card].stage==1{damage+=stadium.map_or(0,|r|r.training);}
  let element=c[a.card].element;
  if attack.coin==3{let m=p.active.as_mut()?;m.damage=(m.damage-30).max(0);}
  if attack.coin==4&&p.hand.len()<10{if let Some(card)=p.deck.pop(){p.hand.push(card);}}
  if attack.heal>0{let m=p.active.as_mut()?;m.damage=(m.damage-attack.heal).max(0);}
  draw(p,attack.draw_self as usize);draw(opponent,attack.draw_foe as usize);
  if attack.discard_mode>0{let m=p.active.as_mut()?;let count=match attack.discard_mode{1=>{if p.zone!=attack.discard_type||m.energy<attack.discard_n{return None;}attack.discard_n},2=>attack.discard_n.min(m.energy),3=>m.energy,_=>return None};
   if attack.discard_mode==2{for i in 0..count{below((m.energy-i) as usize,tape,&mut s.consumed)?;}}
   m.energy-=count;p.discard_energy+=count;
  }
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
 if !s.finished{if let Some(rule)=stadium{let p=&mut s.p[i];if rule.end_floor>p.hand.len() as i32{let n=(rule.end_floor-p.hand.len() as i32) as usize;draw(p,n);}
 if rule.end_heal>0&&p.zone==2{for m in p.active.iter_mut().chain(p.bench.iter_mut()){if m.energy>0{m.damage=(m.damage-rule.end_heal).max(0);}}}
 }}
 s.turn+=1;
 if !s.finished && s.turn>=MAX_TURNS{s.finished=true;s.winner=-1;}
 else if !s.finished{s.current=j;}
 Some(())
}
fn run(input:&[i32])->Option<Vec<i32>>{
 let mut r=Read{s:input,i:0};if r.get()?!=585{return None;}
 let count=r.range(1,80)?;let mut cards=Vec::new();
 for _ in 0..count{
  let kind=r.range(0,29)?;let stage=r.range(0,2)?;let name=r.range(0,79)?;let parent=r.range(-1,79)?;let hp=r.range(if kind==0{1}else{0},500)?;let points=r.range(if kind==0{1}else{0},3)?;let retreat=r.range(0,10)?;let element=r.range(0,8)?;let weakness=r.range(-1,8)?;let n=r.range(if kind==0{1}else{0},4)?;let switch_stage=r.range(-2,2)?;let damaged=r.range(0,1)?;let retreat_discount=r.range(0,2)?;let passive=r.range(0,1)?;let stadium_flips=r.range(0,3)?;let stadium_cap=r.range(0,10)?;let stadium_draw=r.range(0,10)?;let end_floor=r.range(0,3)?;let end_heal=r.range(0,20)?;let plaza=r.range(0,2)?;let training=r.range(0,10)?;let is_ex=r.range(0,1)?;let mart=r.range(0,1)?;let heal=r.range(0,60)?;let heal_mode=r.range(0,2)?;let heal_type=r.range(-1,7)?;let heal_stage=r.range(-1,2)?;let heal_group=r.range(0,1)?;let mut attacks=Vec::with_capacity(n as usize);
  for _ in 0..n{let cost=r.range(0,10)?;let mask=r.range(0,255)?;let damage=r.range(0,500)?;let coin=r.range(0,64)?;let flips=r.range(0,3)?;let per_passive=r.range(0,3)?;let typed_energy=r.range(-1,7)?;let per_head=r.range(-1,90)?;let add=r.range(0,1)?;let metric=r.range(0,16)?;let threshold=r.range(-1,30)?;let multiplier=r.range(0,90)?;let replace=r.range(0,1)?;let discard_mode=r.range(0,3)?;let discard_n=r.range(0,2)?;let discard_type=r.range(-1,7)?;let heal=r.range(0,30)?;let draw_self=r.range(0,1)?;let draw_foe=r.range(0,1)?;attacks.push(Attack{cost,mask,damage,coin,flips,per_passive,typed_energy,per_head,add,metric,threshold,multiplier,replace,discard_mode,discard_n,discard_type,heal,draw_self,draw_foe});}
  cards.push(Card{hp,points,retreat,element,weakness,kind,stage,name,parent,switch_stage,damaged,retreat_discount,passive,stadium_flips,stadium_cap,stadium_draw,end_floor,end_heal,plaza,training,is_ex,mart,heal,heal_mode,heal_type,heal_stage,heal_group,attacks});
 }
 let turn=r.range(0,MAX_TURNS-1)?;let current=r.range(0,1)? as usize;let first=r.range(0,1)? as usize;let stadium_id=r.range(-1,count-1)?;let stadium=if stadium_id<0{None}else{let id=stadium_id as usize;if !(14..=19).contains(&cards[id].kind){return None;}Some(id)};
 let p0=r.player(&cards,turn)?;let p1=r.player(&cards,turn)?;
 let tape_n=r.range(MAX_WORDS,MAX_WORDS)? as usize;let tape=input.get(r.i..r.i+tape_n)?;r.i+=tape_n;
 if r.i!=input.len() || current!=(first+(turn as usize)%2)%2{return None;}
 let mut s=State{turn,current,first,winner:-1,finished:false,consumed:0,coins:0,stadium,p:[p0,p1]};
 let mut out=Vec::with_capacity(4096);frame(&s,&mut out);
 while !s.finished{step(&mut s,&cards,tape)?;frame(&s,&mut out);}
 Some(out)
}
#[no_mangle] pub unsafe extern "C" fn rollout_585(input:*const i32,len:usize,output:*mut i32,cap:usize)->isize{
 if input.is_null()||output.is_null()||len>16384||cap>65536{return -1;}
 match run(slice::from_raw_parts(input,len)){Some(v) if v.len()<=cap=>{std::ptr::copy_nonoverlapping(v.as_ptr(),output,v.len());v.len() as isize},_=>-1}
}
#[cfg(test)] mod tests{
 use super::*;
 #[test] fn rejection_and_shuffle(){let tape=[-1i32,0,1073741824,0];let mut pos=0;assert_eq!(below(2,&tape,&mut pos),Some(0));assert_eq!(pos,2);let mut a=[0,1,2];assert_eq!(shuffle(&mut a,&tape,&mut pos),Some(()));assert_eq!(a,[2,0,1]);assert_eq!(pos,4);assert_eq!(below(1,&tape,&mut pos),None);}
 #[test] fn rejects_invalid(){assert!(run(&[]).is_none());assert!(run(&[585,1,0]).is_none());}
}


