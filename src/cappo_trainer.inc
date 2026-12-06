; Trainer-only gates. State lives in the appended CS, outside saved game data.
trainer_down    db 0
trainer_pending db 0
trainer_blocked db 0
trainer_god     db 0
trainer_frames  db 0
trainer_banner  dw 0
trainer_ink     db 0

; A80F is the RETF of the existing Chinese dialog bridge. Use it to return
; from native near routines without changing their register or stack ABI.
%macro trainer_native 1
    push cs
    push word %%return
    push word 0xa80f
    push word [cs:game_base]
    push word %1
    retf
%%return:
%endmacro

%macro trainer_resume 1
    push bp
    mov bp,sp
    mov word [bp+2],%1
    pop bp
    retf
%endmacro

trainer_irq:
    ; IRQ1 already saved AX and read port 60h. Leave even the original
    ; break/prefix and Shift behavior in place for every other scan byte.
    push bx
    mov bl,al
    and bl,0x7f
    sub bl,0x42
    cmp bl,2
    ja .stock
    push cx
    mov cl,bl
    mov bl,1
    shl bl,cl
    test al,0x80
    jnz .release
    test [cs:trainer_down],bl
    jnz .consumed
    or [cs:trainer_down],bl
    cmp byte [cs:trainer_blocked],0
    jne .consumed
    or [cs:trainer_pending],bl
    jmp short .consumed
.release:
    not bl
    and [cs:trainer_down],bl
.consumed:
    pop cx
    pop bx
    jmp short .ack
.stock:
    pop bx
    or al,al
    js .ack
    cmp al,0x2a
    je .ack
    retf                         ; fall through the padding to 0676h
.ack:
    trainer_resume 0x069b

trainer_password:
    mov byte [cs:trainer_blocked],1
    mov byte [cs:trainer_pending],0
    trainer_native 0xb569
    mov byte [cs:trainer_blocked],0
    mov es,[cs:game_base]
    mov es,[es:0x42b6]
    retf                         ; the patch tail replays PUSH BX

trainer_transition:
    mov byte [cs:trainer_blocked],1
    mov byte [cs:trainer_pending],0
    mov byte [cs:trainer_frames],0
    trainer_native 0xcc66
    trainer_native 0x0ea0
    mov byte [cs:trainer_blocked],0
    retf

trainer_tick:
    pushf
    pushad
    push ds
    push es
    ; XCHG takes the whole snapshot in one instruction even with IRQs enabled.
    xor dx,dx
    xchg dl,[cs:trainer_pending]
    cmp word [0x92f6],0
    jne .done
    cmp byte [cs:trainer_blocked],0
    jne .done

    test dl,1
    jz .heal_key
    xor byte [cs:trainer_god],1
    mov si,trainer_bitmap_2
    mov al,25                    ; yellow
    jz .god_toast
    mov si,trainer_bitmap_1
    mov al,6                     ; green
    or dl,8                      ; repair the whole party on enable
.god_toast:
    call trainer_toast
.heal_key:
    test dl,2
    jz .boost_key
    call trainer_gold
    mov si,trainer_bitmap_3
    mov al,25
    call trainer_toast
.boost_key:
    test dl,4
    jz .party
    mov si,trainer_bitmap_4
    mov al,25
    call trainer_toast
.party:
    test dl,0x0e
    jnz .start_party
    cmp byte [cs:trainer_god],0
    je .done
.start_party:
    mov di,0x8dc7
.droid:
    cmp word [di+0x32],0
    jne .next
    test dl,2
    jnz .repair
    test dl,8
    jz .power
    cmp byte [di+0x9b],0         ; installed core
    je .boost
.repair:
    call trainer_repair
    mov eax,[di+0x2e]
    mov [di+0x2a],eax
    jmp short .boost
.power:
    cmp byte [cs:trainer_god],0
    je .boost
    cmp byte [di+0xc4],0         ; working core
    je .boost
    mov eax,[di+0x2e]
    test eax,eax
    jz .boost
    mov [di+0x2a],eax
.boost:
    test dl,4
    jz .next
    call trainer_boost
.next:
    add di,0x10e
    cmp di,0x91ff
    jb .droid
.done:
    pop es
    pop ds
    popad
    popf
    xor ax,ax
    cmp word [0x8d77],ax
    retf

trainer_repair:
    lea si,[di+0x96]
    mov bp,10
.part:
    mov al,[si+1]
    test al,al
    jz .next
    cmp al,0x0b
    jb .unpacked
    cmp al,0x14
    ja .unpacked
    or byte [si+3],0x3f          ; packed core condition, decoded as 252
    jmp short .native
.unpacked:
    mov byte [si+3],0xff
.native:
    push dx
    push dword [di+0x2a]
    push dword [di+0x2e]
    push word [di+0x34]
    ; 5DE3 uses the installed model/tier to initialize condition, HP and
    ; mitigation. Its core branch also initializes the battery from the item.
    trainer_native 0x5de3
    pop word [di+0x34]
    pop dword [di+0x2e]
    pop dword [di+0x2a]
    pop dx
.next:
    add si,4
    dec bp
    jnz .part
    ret

trainer_gold:
    cmp byte [0x92cf],0x19
    je .hand
    cmp dword [0x92ce],0
    jne .shop_check
.hand:
    mov dword [0x92ce],0xffdc1900
.shop_check:
    cmp byte [0x8d0a],0x19
    je .shop
    cmp word [0x8d03],0
    je .done
    cmp word [0x8db7],0         ; shop pane instead of droid inventory
    jne .done
.shop:
    mov dword [0x8d09],0xffdc1900
.done:
    ret

trainer_boost:
    mov eax,[di+0x22]
    add eax,10000 << 10
    jc .xp_cap
    cmp eax,(65000 << 10) | 1
    jbe .xp_store
.xp_cap:
    mov eax,[di+0x22]
    and eax,1
    or eax,65000 << 10
.xp_store:
    mov [di+0x22],eax
    mov si,di
    mov cl,12
    mov bl,10
.stat:
    cmp cl,3
    jne .add
    mov bl,20
.add:
    mov al,[si]
    add al,bl
    jc .max
    cmp al,250
    jbe .store
.max:
    mov al,250
.store:
    mov [si],al
    inc si
    dec cl
    jnz .stat
    ret

trainer_toast:
    mov [cs:trainer_banner],si
    mov [cs:trainer_ink],al
    mov byte [cs:trainer_frames],45
    mov word [0x9952],-1        ; refresh shop, inventory and stats
    mov byte [0x9917],0xff
    ret

%macro trainer_protect 1
    cmp byte [cs:trainer_god],0
    je %1
    cmp word [di+0x32],0
    jne %1
    cmp byte [di+0xc4],0
    je %1
%endmacro

trainer_hp:
    trainer_protect .stock
    mov byte [0x92ae],0
    trainer_resume 0x8c12       ; bypass HP loss and the damage teardown
.stock:
    mov dx,[si+0x28]
    or dx,dx
    retf

trainer_condition:
    trainer_protect .stock
    trainer_resume 0x8c7a       ; bypass both condition stores and teardown
.stock:
    mov bx,[si+0x28]
    or bx,bx
    retf

trainer_ammo:
    cmp byte [si+3],0
    je .empty
    cmp byte [cs:trainer_god],0
    jne .loaded
    dec byte [si+3]
.loaded:
    retf
.empty:
    trainer_resume 0x9332

trainer_present:
    mov cx,0x7d00
    rep movsw
    pushf
    push bp
    mov bp,sp
    cmp word [bp+10],0x4370     ; the main-loop call to 444E
    jne .done
    pusha
    push ds
    push cs
    pop ds
    cld
    cmp byte [trainer_god],0
    je .toast
    mov di,185*320+293
    mov si,trainer_bitmap_0
    mov dl,6
    call trainer_draw
.toast:
    cmp byte [trainer_frames],0
    je .restore
    dec byte [trainer_frames]
    mov di,57*320+34
    mov si,[trainer_banner]
    mov dl,[trainer_ink]
    call trainer_draw
.restore:
    pop ds
    popa
.done:
    pop bp
    popf
    retf

; DS:SI = byte pitch followed by 10 rows of packed pixels.
; ES:DI = top left of the rectangle in the just-copied VGA page.
trainer_draw:
    lodsb
    mov dh,al
    movzx bp,al
    shl bp,3
    add bp,2
    mov cx,bp
    mov al,dl
    rep stosb
    add di,320
    sub di,bp
    mov bl,10
.line:
    mov al,dl
    stosb
    mov bh,dh
.byte:
    lodsb
    mov ah,al
    mov cx,8
.pixel:
    mov al,5
    shl ah,1
    jnc .background
    mov al,dl
.background:
    stosb
    loop .pixel
    dec bh
    jnz .byte
    mov al,dl
    stosb
    add di,320
    sub di,bp
    dec bl
    jnz .line
    mov cx,bp
    rep stosb
    ret

%include "cappo_trainer_bitmaps.inc"
