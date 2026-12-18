!***********************************************************************
!   XFOIL Studio - extended C API
!
!   Additional bind(c) entry points on top of api.f90 that expose the
!   data a graphical front end needs: the viscous surface pressure
!   distribution, boundary-layer quantities on every panel node,
!   transition locations and the friction / pressure drag split.
!
!   All arrays are double precision (c_double) to avoid the precision
!   loss of the float32 interface in api.f90.
!
!   This file is part of XFOIL Studio and is distributed under the
!   GNU General Public License v3 or later, like XFOIL itself.
!***********************************************************************

module api_ext
    use, intrinsic :: iso_c_binding, only: c_double, c_int, c_bool
    implicit none
contains

    !> Number of panel nodes on the current (paneled) airfoil.
    function xs_n_nodes() bind(c, name='xs_n_nodes')
        use i_xfoil, only: N
        integer(c_int) :: xs_n_nodes
        xs_n_nodes = N
    end function xs_n_nodes

    !> Paneled airfoil coordinates.
    subroutine xs_get_panels(x_out, y_out, n_out) bind(c, name='xs_get_panels')
        use i_xfoil, only: X, Y, N
        integer(c_int), intent(in) :: n_out
        real(c_double), intent(out) :: x_out(n_out), y_out(n_out)
        integer :: i
        do i = 1, min(n_out, N)
            x_out(i) = X(i)
            y_out(i) = Y(i)
        end do
    end subroutine xs_get_panels

    !> Surface distributions on the panel nodes for the current solution.
    !>   cp_inv : inviscid Cp (compressibility corrected)
    !>   cp_vis : viscous Cp (equal to cp_inv for an inviscid solution)
    !>   ue     : edge velocity Ue/Vinf (signed: positive on top surface)
    !>   dstar, theta, cf, h : boundary-layer quantities (zero if inviscid)
    !>   side   : 1 = top surface, 2 = bottom surface
    subroutine xs_get_surface(o_cpi, o_cpv, o_ue, o_ds, o_th, o_cf, o_h, o_side, n_out) &
            bind(c, name='xs_get_surface')
        use s_xfoil, only: comset
        use i_xfoil
        integer(c_int), intent(in) :: n_out
        real(c_double), intent(out) :: o_cpi(n_out), o_cpv(n_out), o_ue(n_out), o_ds(n_out), &
                o_th(n_out), o_cf(n_out), o_h(n_out)
        integer(c_int), intent(out) :: o_side(n_out)

        real :: xbeta, xbfac, xcpinc, xden, qq
        integer :: i, is, ibl, m

        m = min(n_out, N)
        call comset
        xbeta = sqrt(1.0 - MINf**2)
        xbfac = 0.5 * MINf**2 / (1.0 + xbeta)

        do i = 1, m
            ! inviscid Cp from the inviscid surface speed
            xcpinc = 1.0 - (QINv(i) / QINf)**2
            xden = xbeta + xbfac * xcpinc
            o_cpi(i) = xcpinc / xden

            if (LVIsc .and. LIPan) then
                qq = QVIs(i)
            else
                qq = QINv(i)
            end if
            xcpinc = 1.0 - (qq / QINf)**2
            xden = xbeta + xbfac * xcpinc
            o_cpv(i) = xcpinc / xden

            ! split at the stagnation point: XFOIL's IST once the BL exists,
            ! otherwise the sign of the inviscid surface speed
            if (LVIsc .and. LIPan .and. IST > 0) then
                if (i <= IST) then
                    o_side(i) = 1
                else
                    o_side(i) = 2
                end if
            else if (QINv(i) >= 0.0) then
                o_side(i) = 1
            else
                o_side(i) = 2
            end if
            o_ue(i) = (qq / QINf) * (1.0 - TKLam) / (1.0 - TKLam * (qq / QINf)**2)
            o_ds(i) = 0.0; o_th(i) = 0.0; o_cf(i) = 0.0; o_h(i) = 0.0
        end do

        if (LVIsc .and. LIPan) then
            do is = 1, 2
                do ibl = 2, IBLte(is)
                    i = IPAn(ibl, is)
                    if (i < 1 .or. i > m) cycle
                    o_ds(i) = DSTr(ibl, is)
                    o_th(i) = THEt(ibl, is)
                    o_cf(i) = TAU(ibl, is) / (0.5 * QINf**2)
                    if (THEt(ibl, is) > 0.0) o_h(i) = DSTr(ibl, is) / THEt(ibl, is)
                end do
            end do
        end if
    end subroutine xs_get_surface

    !> Integrated results of the current solution.
    subroutine xs_get_results(o_alpha, o_cl, o_cd, o_cdp, o_cdf, o_cm, o_xtrt, o_xtrb, o_cpmin, o_conv, o_visc) &
            bind(c, name='xs_get_results')
        use m_xoper, only: fcpmin
        use i_xfoil
        real(c_double), intent(out) :: o_alpha, o_cl, o_cd, o_cdp, o_cdf, o_cm, o_xtrt, o_xtrb, o_cpmin
        logical(c_bool), intent(out) :: o_conv, o_visc

        call fcpmin
        o_alpha = ALFa / DTOr
        o_cl = CL
        o_cd = CD
        o_cdp = CD - CDF
        o_cdf = CDF
        o_cm = CM
        o_cpmin = CPMn
        o_visc = LVIsc
        o_conv = (.not. LVIsc) .or. LVConv
        if (LVIsc) then
            o_xtrt = XOCtr(1)
            o_xtrb = XOCtr(2)
        else
            o_xtrt = 1.0
            o_xtrb = 1.0
            o_cd = CDP
            o_cdp = CDP
            o_cdf = 0.0
        end if
    end subroutine xs_get_results

    !> Geometric properties of the buffer airfoil.
    subroutine xs_get_geometry(o_t, o_c, o_chord, o_area, o_rle, o_te) &
            bind(c, name='xs_get_geometry')
        use i_xfoil
        real(c_double), intent(out) :: o_t, o_c, o_chord, o_area, o_rle, o_te
        o_t = THIckb
        o_c = CAMbrb
        o_chord = CHOrdb
        o_area = AREab
        o_rle = RADble
        o_te = ANGbte / DTOr
    end subroutine xs_get_geometry

end module api_ext
