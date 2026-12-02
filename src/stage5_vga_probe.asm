; DOSBox-X verification fixture. Captures the live DAC and A000 framebuffer.
bits 16
cpu 386
org 0x100
    jmp install

prev_1c dd 0
prev_16 dd 0
prev_21 dd 0
indos dd 0
old_stack dw 0,0
playing db 0
busy db 0
ticks dw 0
started db 0
keys_used db 0
case_index db '0','0',0
bda_name db 'BDA'
bda_case equ $
    db '00.BIN',0
bda_record times 7 db 0
key_count db 0
key_ptr dw test_keys
palette times 768 db 0

keyboard:
    test ah,ah
    jnz .chain
    cmp byte [cs:playing],0
    jne .chain
    push bx
    push ds
    push cs
    pop ds
    mov bx,[key_ptr]
    cmp bx,test_keys_end
    jae .restore_chain
    cmp byte [started],0
    jne .key
    mov byte [started],1
    mov al,[bx]
    mov [key_count],al
    inc bx
%ifndef MATRIX
    push bx
    push dx
    mov dx,first_intro
    call capture
    pop dx
    pop bx
%endif
.key:
    cmp byte [key_count],0
    je .restore_chain
    mov al,[bx]
    xor ah,ah
    inc bx
    mov [key_ptr],bx
    inc byte [keys_used]
    dec byte [key_count]
    pop ds
    pop bx
    iret
.restore_chain:
    pop ds
    pop bx
.chain:
    jmp far [cs:prev_16]

terminate:
    cmp ah,0x4c
    jne .chain
    cmp byte [cs:started],1
    jne .chain
    pushad
    push ds
    push es
    push cs
    pop es
    mov [es:bda_record+5],al
    mov al,[es:keys_used]
    mov [es:bda_record+6],al
    xor ax,ax
    mov ds,ax
    mov si,0x04f0
    mov di,bda_record
    mov cx,5
    cld
    rep movsb
    push cs
    pop ds
    mov ax,[case_index]
    mov [bda_case],ax
    mov dx,bda_name
    mov ax,0x3c00
    xor cx,cx
    int 0x21
    jc .no_record
    mov bx,ax
    mov dx,bda_record
    mov cx,7
    mov ah,0x40
    int 0x21
    mov ah,0x3e
    int 0x21
.no_record:
    mov byte [started],0
    mov byte [keys_used],0
    inc byte [case_index+1]
    cmp byte [case_index+1],':'
    jb .next
    mov byte [case_index+1],'0'
    inc byte [case_index]
.next:
%ifndef MATRIX
    mov byte [playing],1
    mov dx,done_intro
    call capture
%endif
    pop es
    pop ds
    popad
.chain:
    jmp far [cs:prev_21]

%ifndef MATRIX
timer:
    pushf
    pushad
    push ds
    push es
    cmp byte [cs:busy],0
    jne .chain
    cmp byte [cs:playing],1
    jne .chain
    xor ax,ax
    mov ds,ax
    cmp word [0x24],0x282       ; FILEPLAY original IRQ1 handler
    je .film
    cmp word [0x24],0x066b      ; CAPPO original IRQ1 handler
    jne .chain
    mov es,[0x26]
    cmp dword [es:0x0003],0x00bcd08e
    jne .chain
    cmp word [es:0x0084],0xa000
    jne .chain
    cmp byte [cs:title_taken],0
    jne .game_ticks
    push es
    mov ax,0xa000
    mov es,ax
    mov bx,signature_title
    call match_frame
    pop es
    jne .game_ticks
    mov dx,title
    call safe_capture
    jc .game_ticks
    mov byte [cs:title_taken],1
.game_ticks:
    inc word [cs:ticks]
    mov si,[cs:next_event]
    mov ax,[cs:si]
    cmp [cs:ticks],ax
    jne .chain
    mov cx,[cs:si+2]
    mov dx,[cs:si+4]
    test cx,cx
    jz .game_capture
    add word [cs:next_event],6
    movzx bx,byte [es:0x35]
    and bx,7
    inc byte [es:0x35]
    inc byte [es:0x34]
    shl bx,2
    mov [es:bx+0x36],cx
    mov [es:bx+0x38],dx
    jmp .chain
.game_capture:
    call safe_capture
    jc .retry_game
    add word [cs:next_event],6
    jmp .chain
.retry_game:
    dec word [cs:ticks]
    jmp .chain
.film:
    mov si,[cs:next_film]
    mov bx,[cs:si]
    test bx,bx
    jz .chain
    mov ax,0xa000
    mov es,ax
    call match_frame
    jne .chain
    mov dx,0x3c7
    mov al,254
    out dx,al
    add dx,2
    in al,dx
    cmp al,63                  ; FILEPLAY reaches 60 before the last fade step
    jne .chain
    mov dx,[cs:si+2]
    call safe_capture
    jc .chain
    add word [cs:next_film],4
.chain:
    pop es
    pop ds
    popad
    popf
    jmp far [cs:prev_1c]

match_frame:
    mov di,[cs:bx]
    cmp di,0xffff
    je .done
    mov al,[cs:bx+2]
    cmp [es:di],al
    jne .done
    add bx,3
    jmp match_frame
.done:
    ret

safe_capture:
    lds bx,[cs:indos]
    cmp byte [bx],0
    jne .retry
    call capture
    clc
    ret
.retry:
    stc
    ret

events:
    dw 145,104,0x016f         ; select the original Holamap control
    dw 158,0,holamap
    dw 176,12,0x015e          ; pause
    dw 196,100,0x019a         ; quit
    dw -1,0,0
next_event dw events
next_film dw films
title_taken db 0
first_intro db 'INTRO1.VGA',0
done_intro db 'INTROEND.VGA',0
title db 'TITLE.VGA',0
holamap db 'HOLAMAP.VGA',0
%endif

capture:
    pushf
    pushad
    push ds
    push es
    cli
    mov byte [cs:busy],1
    mov [cs:old_stack],sp
    mov [cs:old_stack+2],ss
    push cs
    pop ss
    mov sp,stack_top
    push cs
    pop ds
    push cs
    pop es
    mov ax,0x3c00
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
    cli
    lss sp,[cs:old_stack]
    mov byte [cs:busy],0
    pop es
    pop ds
    popad
    popf
    ret

%include "stage5_probe.inc"
    times 1536 db 0
stack_top:

%macro hook 3
    mov ax,0x3500+%1
    int 0x21
    mov [%2],bx
    mov [%2+2],es
    mov ax,0x2500+%1
    mov dx,%3
    int 0x21
%endmacro

install:
    hook 0x16,prev_16,keyboard
    hook 0x21,prev_21,terminate
%ifndef MATRIX
    mov ah,0x34
    int 0x21
    mov [indos],bx
    mov [indos+2],es
    hook 0x1c,prev_1c,timer
%endif
    mov ax,0x3100
    mov dx,(stack_top-$$+0x10f)/16
    int 0x21
