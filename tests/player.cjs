const assert=require('node:assert/strict'),fs=require('fs'),vm=require('vm')
const js=fs.readFileSync('ui/review.html','utf8').split('<script>')[1].split('</script>')[0]
new vm.Script(js)
const rows=[1,1.1,1.2].map(video_timestamp=>({video_timestamp,state:'CAST_CONFIRMED'}))
rows[1].state='CANCELLED'
let saved=0, selected=null
const el={checked:true,addEventListener(){},contains:t=>t?.tagName==='INPUT',children:[],click(){saved++}}
const v={currentTime:0,paused:false,pause(){this.paused=true},play(){this.paused=false}}
const ctx={v,show:i=>selected=i,loading:false,dirty:false,busy:false,document:{},$:()=>el,items:rows,requestAnimationFrame(){}}
vm.runInNewContext(js.slice(js.indexOf('let lastPTS'),js.indexOf('window.onbeforeunload')),ctx)
v.currentTime=1.3;v.ontimeupdate();assert.equal(v.currentTime,1);assert(v.paused)
v.paused=false;v.onplay();v.currentTime=1.04;v.ontimeupdate();assert(!v.paused)
v.currentTime=1.3;v.ontimeupdate();assert.equal(v.currentTime,1.2);assert.equal(selected,2)
const key=(tagName,code)=>ctx.document.onkeydown({target:{tagName},key:code,code,preventDefault(){}})
key('INPUT','Space');assert(v.paused);key('DIV','Space');assert(!v.paused)
key('INPUT','Enter');assert.equal(saved,1)
