; DOSBox-X fixture using the original CAPPO mouse and keyboard FIFOs.
; Each capture contains the active 256-color DAC followed by VGA pixels.
bits 16
cpu 386
org 0x100
    jmp install

prev_1c dd 0
indos dd 0
old_stack dw 0,0
ticks dw 0
next_event dw events
busy db 0
palette times 768 db 0

timer:
    pushf
    pusha
    push ds
    push es
    cmp byte [cs:busy],0
    jne .chain
    xor ax,ax
    mov ds,ax
    cmp word [0x24],0x066b       ; CAPPO's original IRQ1 entry
    jne .chain
    mov es,[0x26]
    cmp dword [es:0x0003],0x00bcd08e ; MOV SS,AX; MOV SP,0200h
    jne .chain
    cmp word [es:0x0084],0xa000
    jne .chain
    inc word [cs:ticks]
    mov si,[cs:next_event]
    mov ax,[cs:si]
    cmp [cs:ticks],ax
    jne .chain
    mov cx,[cs:si+2]
    mov dx,[cs:si+4]
    add word [cs:next_event],6
    test cx,cx
    jz .capture
    cmp cx,-1
    je .key
    cmp cx,-2
    je .map_anchor
.click:
    movzx bx,byte [es:0x35]
    and bx,7
    inc byte [es:0x35]
    inc byte [es:0x34]
    shl bx,2
    mov [es:bx+0x36],cx
    mov [es:bx+0x38],dx
    jmp .chain
.map_anchor:
    ; Position the viewport at the original coordinates of a vector label.
    mov ax,es
    add ax,0xe4f
    mov ds,ax
    mov bx,dx
    mov ax,[cs:bx]
    mov [0x92da],ax
    mov ax,[cs:bx+2]
    mov [0x92dc],ax
    mov ax,[cs:bx+4]
    mov [0x92de],ax
    mov cx,104
    mov dx,0x016f
    jmp .click
.key:
    movzx bx,byte [es:0x57]
    and bx,7
    inc byte [es:0x57]
    inc byte [es:0x56]
    mov [es:bx+0x58],dl
    jmp .chain
.capture:
    lds bx,[cs:indos]
    cmp byte [bx],0
    je .capture_now
    sub word [cs:next_event],6
    dec word [cs:ticks]
    jmp .chain
.capture_now:
    mov byte [cs:busy],1
    cli
    mov [cs:old_stack],sp
    mov [cs:old_stack+2],ss
    push cs
    pop ss
    mov sp,stack_top
    call dump
    cli
    lss sp,[cs:old_stack]
    mov byte [cs:busy],0
.chain:
    pop es
    pop ds
    popa
    popf
    jmp far [cs:prev_1c]

dump:
    push cs
    pop ds
    push cs
    pop es
    mov ah,0x3c
    xor cx,cx
    int 0x21
    jc .done
    mov bx,ax
    mov dx,0x3c7
    xor al,al
    out dx,al
    add dx,2
    mov di,palette
    mov cx,768
    cld
    rep insb
    mov dx,palette
    mov cx,768
    mov ah,0x40
    int 0x21
    mov ax,0xa000
    mov ds,ax
    xor dx,dx
    mov cx,64000
    mov ah,0x40
    int 0x21
    mov ah,0x3e
    int 0x21
.done:
    ret

%macro click 4
    dw %1,%2,(%4 << 8)|%3
%endmacro
events:
%ifdef LOAD_ONLY
    dw 145,0,load_preflight
    dw 153,-1,0x40               ; F6: load
    dw 180,0,load
    click 190,130,159,1          ; cancel load, then reopen it
    dw 212,-1,0x40
    click 235,130,88,1           ; right column, first slot -> CAPTIVE5.SAV
    dw 256,0,load_confirm
    click 269,95,97,1            ; confirm load
    dw 312,0,load_success
    click 332,12,94,1
    click 351,100,160,1          ; quit after captures
%else
    click 145,104,111,1
    dw 158,0,holamap
    dw 169,-2,system_view
    dw 186,0,holamap_system
    dw 190,-2,credits_view
    dw 208,0,holamap_credits
    dw 213,-2,mission_view
    click 230,12,94,1
    dw 250,0,pause
    click 260,100,75,1           ; master sound toggle
    click 275,61,88,1            ; SFX half of the row
    dw 290,0,pause_sound
    click 300,100,126,1          ; resume
    dw 320,-1,0x41               ; F7: save
    dw 337,0,save
    click 348,130,88,1
    click 372,95,97,1            ; handle a pre-existing fixture save
    dw 402,-1,0x41
    click 423,130,88,1
    dw 440,0,overwrite
    click 451,95,112,1           ; cancel overwrite
    click 472,103,144,1          ; format, only present in the save list
    dw 490,0,format_menu
    click 501,130,109,1          ; DF3, right column and second row
    dw 519,0,format_confirm
    click 529,95,97,1            ; main-disk format status
    dw 546,0,format_result
    click 558,130,159,1          ; cancel save list
    click 572,12,94,1
    click 593,100,160,1          ; quit after captures
%endif
    dw -1,0,0

system_view dw 4,650,660
credits_view dw 3,-830,-1215
mission_view dw 8,72,56
holamap db 'HOLAMAP.VGA',0
holamap_system db 'HOLASYS.VGA',0
holamap_credits db 'HOLACRED.VGA',0
pause: db 'PAUSE.VGA',0
pause_sound db 'PAUSESND.VGA',0
save db 'SAVE.VGA',0
load db 'LOAD.VGA',0
overwrite db 'OVERWRIT.VGA',0
load_confirm db 'LOADOK.VGA',0
load_success db 'LOADED.VGA',0
load_preflight db 'PREFLGHT.VGA',0
format_menu db 'FORMAT.VGA',0
format_confirm db 'FORMATOK.VGA',0
format_result db 'FORMATNO.VGA',0

    times 1024 db 0
stack_top:

install:
    mov ax,0x351c
    int 0x21
    mov [prev_1c],bx
    mov [prev_1c+2],es
    mov ah,0x34
    int 0x21
    mov [indos],bx
    mov [indos+2],es
    mov ax,0x251c
    mov dx,timer
    int 0x21
    mov ax,0x3100
    mov dx,(stack_top-$$+0x10f)/16
    int 0x21

